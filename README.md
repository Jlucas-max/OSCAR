# Implante de Ouro

Premiação interna estilo Oscar dos gestores de tráfego da Prospecta Odonto: votação, contagem regressiva, abertura 3D com trilha sonora e cerimônia com envelopes.

## Arquivos

- `site/index.html`: o site inteiro (uma página só). `site/implante.glb` é o troféu 3D e fica ao lado.
- `servidor.py`: backend do login e dos votos. Só biblioteca padrão do Python 3.8+, banco SQLite num arquivo. Entrega a pasta `site/` e a API no mesmo endereço.
- `teste_servidor.py`: confere todas as regras (`python3 teste_servidor.py`).
- `claude-artifact/`: versão antiga publicada como artifact do Claude.

## Rodar

```
ADMIN_SENHA='senha-do-admin' python3 servidor.py --porta 8080 --dados /caminho/votos.db
```

- Escuta em `127.0.0.1` (use `--host 0.0.0.0` só se não houver proxy na frente). Ponha o nginx/caddy com HTTPS apontando pra essa porta.
- `ADMIN_SENHA` é gravada (como hash) a cada início. Sem ela, a conta `admin` não entra.
- Guarde o arquivo `--dados` fora da pasta `site/`: é onde ficam os votos. Atualizar o site (`git pull`) não mexe nele.
- Primeira vez: entrar como `admin` → Ajustes → Salvar (gestores, ordem dos cartões e números já vêm preenchidos).

## Regras

- Login: primeiro nome (maiúscula, acento e espaços extras não importam) + senha. Votantes: Igor, Jota, Arthur, Rafael, Leonardo, João, Luiz, Jhonatan, CasaGrandi, Matheus J, Samanta, Joice, Letícia, Beatriz, Jéssica. Senha de todos: `12345678`.
- Cada pessoa vota uma vez; não dá pra mudar depois.
- Conta `voto` (senha `12345678`): não vota; só vê a tabela de quem votou em quem, e só depois que a cerimônia começa.
- Gestor que também é votante não vota em si mesmo (o servidor descarta).
- Votação fecha na sexta, 11/12 às 17:30 (Brasília), ou quando o admin começa a cerimônia.
- Os votos só aparecem na cerimônia; a contagem é feita no servidor.
- 20 senhas erradas para o mesmo nome em 10 minutos bloqueiam aquele nome por um tempo.

## API

`POST /rest/v1/rpc/<função>` com corpo JSON. Erro volta com status 4xx e `{"message": "<código>"}`.

| Função | Corpo | Resposta |
|---|---|---|
| `estado_publico` | `{}` | `{config, resultado}` |
| `entrar` | `{p_nome, p_senha}` | `{nome, admin, votou}` |
| `votar` | `{p_nome, p_senha, p_b: {categoria: índice}}` | `{ok}` · erros `ja_votou`, `votacao_fechada`, `admin_nao_vota` |
| `admin_config` | `{p_nome, p_senha, p_config}` | `{ok}` |
| `admin_publicar` | `{p_nome, p_senha}` | `{t: {categoria: [votos por gestor]}, n, at}` |
| `admin_reabrir` | `{p_nome, p_senha, p_apagar}` | `{ok}` (`p_apagar: true` zera os votos) |
| `votos_detalhe` | `{p_nome, p_senha}` (conta `voto`) | `{votos: [{nome, b}]}` · erros `so_visor`, `ainda_nao` |
| `admin_votos` | `{p_nome, p_senha}` | `{votaram: [...], faltam: [...]}` |

Erros de login: `login_invalido` (401), `so_admin` (403), `muitas_tentativas` (429).
