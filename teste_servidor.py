"""Teste do servidor.py: python3 teste_servidor.py (sobe um servidor temporário e confere as regras)."""
import json, os, tempfile, threading, time, urllib.request, urllib.error
import servidor

db = os.path.join(tempfile.mkdtemp(), 't.db')
srv = servidor.criar(0, db, senha_admin='adm-teste'); porta = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

def rpc(fn, **a):
    r = urllib.request.Request(f'http://127.0.0.1:{porta}/rest/v1/rpc/{fn}', json.dumps(a).encode(), {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(r) as x: return x.status, json.load(x)
    except urllib.error.HTTPError as e: return e.code, json.load(e)

ADM = dict(p_nome='Admin', p_senha='adm-teste')
G = ['Leonardo', 'Igor', 'Rafael', 'Jota', 'Luiz', 'Arthur']
assert rpc('estado_publico') == (200, {'config': None, 'resultado': None})
assert rpc('entrar', p_nome='jota', p_senha='errada')[1]['message'] == 'login_invalido'
assert rpc('entrar', p_nome='  JOAO ', p_senha='12345678')[1] == {'nome': 'João', 'admin': False, 'votou': False, 'visor': False}
assert rpc('admin_config', p_nome='Jota', p_senha='12345678', p_config={})[1]['message'] == 'so_admin'
assert rpc('votar', p_nome='Jota', p_senha='12345678', p_b={})[1]['message'] == 'votacao_fechada'  # sem config
cfg = {'name': 'Implante de Ouro', 'at': int(time.time() * 1000) + 864e5, 'gestores': G, 'data': {}}
assert rpc('admin_config', **ADM, p_config=cfg)[0] == 200
# Jota é o gestor 3: o voto nele mesmo é descartado; índice fora da lista e chave estranha também
assert rpc('votar', p_nome='jota', p_senha='12345678', p_b={'ano': 3, 'firme': 1, 'cs': 99, 'X!': 0})[0] == 200
assert rpc('votar', p_nome='Jota', p_senha='12345678', p_b={'ano': 2})[1]['message'] == 'ja_votou'
assert rpc('votar', p_nome='Letícia', p_senha='12345678', p_b={'ano': 3, 'firme': 1})[0] == 200
assert rpc('votar', **ADM, p_b={'ano': 1})[1]['message'] == 'admin_nao_vota'
assert rpc('entrar', p_nome='jota', p_senha='12345678')[1]['votou'] is True
v = rpc('admin_votos', **ADM)[1]; assert v['votaram'] == ['Jota', 'Letícia'] and len(v['faltam']) == 13, v
V = dict(p_nome='Voto', p_senha='12345678')
assert rpc('entrar', **V)[1]['visor'] is True and rpc('entrar', p_nome='jota', p_senha='12345678')[1]['visor'] is False
assert rpc('votar', **V, p_b={'ano': 1})[1]['message'] == 'admin_nao_vota'
assert rpc('votos_detalhe', **V)[1]['message'] == 'ainda_nao'  # antes da cerimônia ninguém vê
assert rpc('votos_detalhe', **ADM)[1]['message'] == 'so_visor'
assert rpc('votos_detalhe', p_nome='jota', p_senha='12345678')[1]['message'] == 'so_visor'
res = rpc('admin_publicar', **ADM)[1]
d = rpc('votos_detalhe', **V)[1]['votos']
assert d == [{'nome': 'Jota', 'b': {'firme': 1}}, {'nome': 'Letícia', 'b': {'ano': 3, 'firme': 1}}], d
assert res['n'] == 2 and res['t'] == {'firme': [0, 2, 0, 0, 0, 0], 'ano': [0, 0, 0, 1, 0, 0]}, res
assert rpc('votar', p_nome='Igor', p_senha='12345678', p_b={'ano': 0})[1]['message'] == 'votacao_fechada'  # já publicado
assert rpc('estado_publico')[1]['resultado']['n'] == 2
assert rpc('admin_reabrir', **ADM, p_apagar=True)[0] == 200
assert rpc('estado_publico')[1]['resultado'] is None and rpc('admin_votos', **ADM)[1]['votaram'] == []
assert rpc('nao_existe')[0] == 404
with urllib.request.urlopen(f'http://127.0.0.1:{porta}/') as x: assert x.headers['Cache-Control'] == 'no-cache'
with urllib.request.urlopen(f'http://127.0.0.1:{porta}/implante.glb') as x: assert x.headers['Content-Type'] == 'model/gltf-binary'
for _ in range(20): rpc('entrar', p_nome='igor', p_senha='x')
assert rpc('entrar', p_nome='igor', p_senha='12345678')[1]['message'] == 'muitas_tentativas'
assert rpc('entrar', p_nome='Samanta', p_senha='12345678')[0] == 200  # outra pessoa na mesma internet segue entrando
print('ok: todas as regras conferem')
