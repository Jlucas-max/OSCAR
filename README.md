# Implante de Ouro

Premiação interna estilo Oscar dos gestores de tráfego da Prospecta Odonto: votação, contagem regressiva, abertura 3D com trilha sonora e cerimônia com envelopes.

## Pastas

- `site/`: versão para hospedar fora do Claude (VPS). Login por primeiro nome + senha, cada pessoa vota uma vez, conta `admin` separada para configurar e abrir a cerimônia.
  - A página chama o banco em `POST /rest/v1/rpc/<função>` (constantes `SB_URL` e `SB_KEY` no topo do script principal).
  - `implante.glb` é o troféu 3D e precisa ficar ao lado do `index.html`.
- `supabase.sql`: banco no formato Supabase com todas as funções que a página usa (`estado_publico`, `entrar`, `votar`, `admin_config`, `admin_publicar`, `admin_reabrir`, `admin_votos`). Serve de referência das regras caso o banco seja outro.
- `claude-artifact/`: versão publicada como artifact do Claude (usa a conta Claude para login; só abre para quem tem conta).

## Status

Falta o servidor do banco na VPS (Ubuntu). Até lá, `site/index.html` abre mas mostra "Não deu pra carregar a premiação".

## Votantes

Igor, Jota, Arthur, Rafael, Leonardo, João, Luiz, Jhonatan, CasaGrandi, Matheus J, Samanta, Joice, Letícia, Beatriz. Senha inicial de todos: `12345678`.
