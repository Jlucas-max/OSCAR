#!/usr/bin/env python3
"""Implante de Ouro: backend da votação (login por nome, 1 voto por pessoa, contagem no servidor).

Só biblioteca padrão do Python 3.8+. Entrega a pasta site/ e responde POST /rest/v1/rpc/<função>.

  ADMIN_SENHA='sua-senha' python3 servidor.py --porta 8080 --dados /var/lib/implante/votos.db

ADMIN_SENHA é gravada (como hash) a cada início; sem ela a conta admin fica sem acesso.
Escuta em 127.0.0.1 por padrão: ponha o nginx/caddy do servidor na frente (HTTPS).
"""
import argparse, hashlib, hmac, json, os, re, secrets, sqlite3, threading, time, unicodedata
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ELEITORES = ['Igor', 'Jota', 'Arthur', 'Rafael', 'Leonardo', 'João', 'Luiz', 'Jhonatan',
             'CasaGrandi', 'Matheus J', 'Samanta', 'Joice', 'Letícia', 'Beatriz', 'Jéssica']
SENHA_PADRAO = '12345678'
VISOR = 'voto'  # conta que só consulta quem votou em quem, depois que a cerimônia começa
SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'site')


class Erro(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg); self.status = status


def norm(t):
    t = unicodedata.normalize('NFD', str(t or ''))
    t = ''.join(c for c in t if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', t.lower().strip())


def hash_senha(senha, sal=None):
    sal = sal or secrets.token_hex(16)
    h = hashlib.scrypt(str(senha).encode(), salt=sal.encode(), n=2 ** 14, r=8, p=1).hex()
    return f'{sal}${h}'


def confere(senha, guardado):
    return hmac.compare_digest(hash_senha(senha, guardado.split('$', 1)[0]), guardado)


agora_ms = lambda: int(time.time() * 1000)


class Banco:
    def __init__(self, arquivo, senha_admin=None):
        self.c = sqlite3.connect(arquivo, check_same_thread=False, isolation_level=None)
        self.lock = threading.Lock()
        self.c.executescript('''
          pragma journal_mode=wal;
          create table if not exists eleitores(chave text primary key, nome text not null, senha text not null, admin int not null default 0);
          create table if not exists votos(chave text primary key references eleitores(chave), b text not null, me int not null, em int not null);
          create table if not exists estado(id int primary key check(id=1), config text, resultado text);
          insert or ignore into estado(id) values(1);''')
        for n in ELEITORES:
            self.c.execute('insert or ignore into eleitores(chave,nome,senha) values(?,?,?)', (norm(n), n, hash_senha(SENHA_PADRAO)))
        self.c.execute('insert or ignore into eleitores(chave,nome,senha) values(?,?,?)', (VISOR, VISOR, hash_senha(SENHA_PADRAO)))
        if senha_admin:
            self.c.execute('insert into eleitores(chave,nome,senha,admin) values(?,?,?,1) '
                           'on conflict(chave) do update set senha=excluded.senha, admin=1',
                           ('admin', 'admin', hash_senha(senha_admin)))
        self.falhas = {}  # (ip, nome) -> horários de logins errados; por nome pra quem divide a internet do escritório não travar junto

    def _estado(self):
        cfg, res = self.c.execute('select config, resultado from estado where id=1').fetchone()
        return (json.loads(cfg) if cfg else None), (json.loads(res) if res else None)

    def auth(self, a, ip, admin=False):
        t, k = time.time(), (ip, norm(a.get('p_nome'))); f = [x for x in self.falhas.get(k, []) if t - x < 600]
        if len(f) >= 20:
            raise Erro('muitas_tentativas', 429)
        r = self.c.execute('select chave,nome,senha,admin from eleitores where chave=?', (norm(a.get('p_nome')),)).fetchone()
        if not r or not confere(a.get('p_senha') or '', r[2]):
            self.falhas[k] = f + [t]
            raise Erro('login_invalido', 401)
        if admin and not r[3]:
            raise Erro('so_admin', 403)
        return {'chave': r[0], 'nome': r[1], 'admin': bool(r[3])}

    # --- funções chamadas pela página ---
    def estado_publico(self, a, ip):
        cfg, res = self._estado()
        return {'config': cfg, 'resultado': res}

    def entrar(self, a, ip):
        e = self.auth(a, ip)
        votou = self.c.execute('select 1 from votos where chave=?', (e['chave'],)).fetchone() is not None
        return {'nome': e['nome'], 'admin': e['admin'], 'votou': votou, 'visor': e['chave'] == VISOR}

    def votar(self, a, ip):
        e = self.auth(a, ip)
        if e['admin'] or e['chave'] == VISOR:
            raise Erro('admin_nao_vota')
        cfg, res = self._estado()
        if not cfg or res or int(cfg.get('at') or 0) <= agora_ms():
            raise Erro('votacao_fechada')
        g = cfg.get('gestores') or []
        me = next((i for i, x in enumerate(g) if norm(x) == e['chave']), -1)  # gestor não vota em si mesmo
        b = a.get('p_b') if isinstance(a.get('p_b'), dict) else {}
        limpo = {k: v for k, v in b.items()
                 if re.fullmatch(r'[a-z]{1,20}', str(k)) and type(v) is int and 0 <= v < len(g) and v != me}
        try:
            self.c.execute('insert into votos(chave,b,me,em) values(?,?,?,?)', (e['chave'], json.dumps(limpo), me, agora_ms()))
        except sqlite3.IntegrityError:
            raise Erro('ja_votou', 409)
        return {'ok': True}

    def admin_config(self, a, ip):
        self.auth(a, ip, True)
        c = a.get('p_config')
        if not isinstance(c, dict) or len(json.dumps(c)) > 20000:
            raise Erro('config_invalida')
        self.c.execute('update estado set config=? where id=1', (json.dumps(c),))
        return {'ok': True}

    def admin_publicar(self, a, ip):
        self.auth(a, ip, True)
        cfg, _ = self._estado()
        n = len((cfg or {}).get('gestores') or [])
        t, total = {}, 0
        for (b,) in self.c.execute('select b from votos'):
            total += 1
            for k, i in json.loads(b).items():
                if 0 <= i < n:
                    t.setdefault(k, [0] * n)[i] += 1
        res = {'t': t, 'n': total, 'at': agora_ms()}
        self.c.execute('update estado set resultado=? where id=1', (json.dumps(res),))
        return res

    def admin_reabrir(self, a, ip):
        self.auth(a, ip, True)
        if a.get('p_apagar') is True:
            self.c.execute('delete from votos')
        self.c.execute('update estado set resultado=null where id=1')
        return {'ok': True}

    def admin_votos(self, a, ip):
        self.auth(a, ip, True)
        rows = self.c.execute('select e.nome, v.chave is not null from eleitores e left join votos v using(chave) '
                              'where e.admin=0 and e.chave<>? order by e.nome', (VISOR,)).fetchall()
        return {'votaram': [n for n, v in rows if v], 'faltam': [n for n, v in rows if not v]}

    def votos_detalhe(self, a, ip):
        e = self.auth(a, ip)
        if e['chave'] != VISOR:
            raise Erro('so_visor', 403)
        if self._estado()[1] is None:
            raise Erro('ainda_nao', 403)  # só depois que a cerimônia começa
        rows = self.c.execute('select e.nome, v.b from votos v join eleitores e using(chave) order by e.nome').fetchall()
        return {'votos': [{'nome': n, 'b': json.loads(b)} for n, b in rows]}

    FUNCOES = ('votos_detalhe', 'estado_publico', 'entrar', 'votar', 'admin_config', 'admin_publicar', 'admin_reabrir', 'admin_votos')

    def chamar(self, fn, args, ip):
        with self.lock:  # uma operação por vez: o SQLite e a regra de 1 voto ficam simples
            return getattr(self, fn)(args, ip)


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.glb': 'model/gltf-binary', '.js': 'text/javascript'}
    banco = None

    def ip(self):
        fw = self.headers.get('X-Forwarded-For')
        return fw.split(',')[0].strip() if fw and self.client_address[0] in ('127.0.0.1', '::1') else self.client_address[0]

    def responder(self, status, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers(); self.wfile.write(b)

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        if self.command in ('GET', 'HEAD') and self.path.split('?')[0].endswith(('/', '.html')):
            self.send_header('Cache-Control', 'no-cache')  # página sempre confere se mudou: atualização aparece no F5
        super().end_headers()

    def list_directory(self, path):  # sem listagem de pastas
        self.send_error(404); return None

    def do_POST(self):
        m = re.fullmatch(r'/rest/v1/rpc/(\w+)', self.path.split('?')[0])
        if not m or m.group(1) not in Banco.FUNCOES:
            return self.responder(404, {'message': 'nao_existe'})
        n = int(self.headers.get('Content-Length') or 0)
        if n > 65536:
            return self.responder(413, {'message': 'grande_demais'})
        try:
            args = json.loads(self.rfile.read(n) or b'{}')
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            return self.responder(400, {'message': 'json_invalido'})
        try:
            self.responder(200, self.banco.chamar(m.group(1), args, self.ip()))
        except Erro as e:
            self.responder(e.status, {'message': str(e)})


def criar(porta, arquivo, host='127.0.0.1', senha_admin=None):
    Handler.banco = Banco(arquivo, senha_admin)
    return ThreadingHTTPServer((host, porta), partial(Handler, directory=SITE))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Implante de Ouro: servidor da votação')
    p.add_argument('--porta', type=int, default=8080)
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--dados', default='votos.db', help='arquivo do banco SQLite (fica fora da pasta site/)')
    o = p.parse_args()
    s = criar(o.porta, o.dados, o.host, os.environ.get('ADMIN_SENHA'))
    print(f'Implante de Ouro em http://{o.host}:{o.porta}  (banco: {o.dados})', flush=True)
    s.serve_forever()
