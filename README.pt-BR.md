# Agendamento para barbearia

[English](README.md)

Site de agendamento para barbearia: calendário semanal, horário que duas pessoas não conseguem pegar ao mesmo tempo, pagamento no Pix opcional e painel do dono com login JWT. A marca da demonstração, Quinta Navalha, é inventada.

FastAPI e PostgreSQL atrás, Astro e Tailwind CSS na frente. Em produção é um serviço só: o FastAPI entrega também o site.

**Situação:** testado sem pagamento e com Pix simulado. A integração com o Mercado Pago foi escrita pela documentação e ainda não foi testada com conta real.

**Demonstração:** [site](https://barbearia-production-c437e2b9.up.railway.app) e [painel](https://barbearia-production-c437e2b9.up.railway.app/painel/), que pede o login do dono. Para conhecer o painel, use a [cópia estática](https://felipebsa.com.br/clientes/barbearia/painel.html) (qualquer senha entra). Ela pode estar atrás deste código.

## Telas

Os clientes são inventados. A primeira tela é o painel do dono, com as reservas da semana.

![Painel do dono com as reservas da semana](.github/assets/screenshots/dashboard.png)

| Site | Escolha do serviço e do horário |
|---|---|
| ![Site](.github/assets/screenshots/site.png) | ![Escolha do serviço e do horário](.github/assets/screenshots/booking.png) |

## Rodar no computador

Só com o Docker aberto:

```bash
docker compose up --build -d
docker compose exec site python demo.py    # opcional: clientes inventados
```

O site fica em http://localhost:4000 e o painel em http://localhost:4000/painel (usuário `dono`, senha `navalha123`). `docker compose down` desliga e guarda os dados; `docker compose down -v` apaga tudo.

### Para programar

```bash
docker compose up -d db     # PostgreSQL na porta 5434

cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # preencha ADMIN_PASSWORD e SECRET_KEY
alembic upgrade head
uvicorn main:app --reload

cd ../frontend              # em outro terminal
npm install
npm run dev                 # http://localhost:4321 e http://localhost:4321/painel
```

Testes: `pytest` dentro de `backend`.

## Primeiros passos no painel

1. **Serviços**: cadastre nome, preço e quantos horários seguidos cada um ocupa (luzes = 2).
2. **Ajustes**: a semana normal já vem montada (segunda a sábado, das 8h às 20h, a cada 45 minutos, com almoço). Mude o horário e a pausa de cada dia, o intervalo (30 min, 45 min ou 1 hora), folgas e férias, e quantas semanas o cliente vê (1 a 4).
3. **Agenda > Ajustar dia**: muda uma data só. Não atender, atender em outro horário ou abrir um horário a mais. Dá para desfazer.
4. Cliente fixo: toque no horário livre e escolha **Toda semana** ou **A cada 2 semanas** em Repetir. Ele continua marcado até o dono parar.
5. **Colocar na tela do celular**: o painel vira um ícone e abre como aplicativo.

Nome, WhatsApp, endereço, fotos e os prazos de atraso e desistência ficam em `frontend/src/barbearia.ts`. A devolução é sempre decisão do dono: no painel, toque na reserva e escolha cancelar com ou sem devolver o Pix.

Em **Serviços** fica também a contagem de serviços feitos. Cada reserva entra depois que o horário termina; toque nela e em **Não veio** para tirar uma falta, ou em um horário livre que já passou para anotar quem chegou sem marcar.

A aba **Clientes** procura pelo apelido ou WhatsApp e mostra os próximos horários e as últimas visitas. Tocando em uma reserva dá para corrigir o nome ou o WhatsApp, marcar de novo e cancelar, com um botão para desfazer.

Se o cliente resolver fazer mais alguma coisa na hora, toque na reserva e em **Adicionar serviço**. O preço soma, e o painel mostra quanto falta cobrar no local. O site não cobra de novo.

## Lembretes

Na véspera, a Agenda mostra **Lembrar clientes de amanhã**. Cada nome abre o WhatsApp do dono com a mensagem pronta, sem custo de envio. Às 18h, quem ligou os avisos recebe uma notificação para não esquecer.

## Como a agenda se monta

Os ajustes viram horários para as próximas 13 semanas, e o servidor confere isso a cada minuto. Mudar os ajustes só troca horário livre: reserva feita continua valendo, e o painel avisa quais ficaram fora do novo expediente. O que foi aberto ou fechado à mão também é mantido, menos nos dias em que se marca folga ou outro horário. Folga vence o horário de uma data, que vence a semana normal. As regras estão em `backend/schedule.py`.

## Organização do backend

| Onde | O que tem |
|---|---|
| `models/`, `schemas/`, `routes/` | Tabelas, formato dos dados e rotas, um arquivo por assunto |
| `booking.py` | Regras da reserva |
| `schedule.py` | Ajustes que viram horários |
| `regulars.py` | Clientes fixos |
| `pix.py` | Pix simulado e Mercado Pago |
| `alerts.py` | Avisos de reserva nova e de lembretes |
| `backup.py` | Cópia e restauração do banco |

## Avisos de reserva nova

No painel, **Avisar neste aparelho** liga as notificações (Web Push, sem custo e sem aplicativo). Cada reserva feita ou desmarcada pelo cliente no site avisa uma vez, com o painel aberto ou fechado. O site precisa estar em HTTPS, e no iPhone o painel precisa ser adicionado à Tela de Início antes. Sair do painel ou trocar a senha desliga os avisos. A chave dos avisos sai da `SECRET_KEY`: se ela mudar, ligue os avisos de novo.

## Modos de pagamento

`PAYMENT_PROVIDER` escolhe um deles, e os textos do site acompanham. Para trocar, basta reiniciar.

| Valor | Como funciona |
|---|---|
| `none` | A reserva vale assim que o cliente põe o apelido e o WhatsApp. Ele paga na barbearia. Cada WhatsApp pode ter até 3 horários futuros marcados, e cada conexão, até 10 |
| `simulated` | Pix de mentira, para testar |
| `mercadopago` | Pix de verdade, com confirmação automática |

## Login do painel

A conta do dono é criada a partir de `ADMIN_USERNAME` e `ADMIN_PASSWORD` quando o servidor liga, e a senha fica guardada como hash bcrypt. `POST /api/auth/login` devolve um JWT, que vai no cabeçalho `Authorization: Bearer` e vale `TOKEN_EXPIRE_DAYS` dias. Para trocar a senha, mude a variável e reinicie: os tokens antigos param de valer.

## Como a reserva com Pix funciona

| Momento | O que acontece |
|---|---|
| Tocou no horário | Bloqueado por 2 minutos para digitar o apelido e o WhatsApp |
| Gerou o Pix | Mais 5 minutos para pagar |
| Pagou | O sistema consulta o Mercado Pago e confirma |
| Não pagou | A cobrança é cancelada e o horário volta para a agenda |
| Pagou atrasado | Recupera o horário se ainda estiver livre; se não, devolve o Pix |

O bloqueio é feito no PostgreSQL (`SELECT ... FOR UPDATE`), então dois cliques no mesmo instante têm um vencedor só. As regras estão em `backend/booking.py`.

## Publicar no Railway

1. Crie um projeto a partir deste repositório e adicione um PostgreSQL.
2. No serviço do site, em Variables:
   - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}`
   - `ADMIN_USERNAME` e `ADMIN_PASSWORD` = login do painel, senha com 8 caracteres ou mais
   - `SECRET_KEY` = saída de `openssl rand -hex 32`
   - `PAYMENT_PROVIDER` = `none` para começar sem pagamento pelo site
3. Gere o domínio em Settings > Networking. Deixe uma réplica só.

**Com `simulated`, qualquer pessoa confirma reserva sem pagar.** Não divulgue o link antes de trocar.

## Backup

1. No Railway, abra o serviço do PostgreSQL, aba **Backups**, e ligue o agendamento diário e o semanal. Essas cópias ficam dentro do Railway e somem se o volume for apagado.
2. De vez em quando, guarde uma cópia fora de lá. No seu computador, dentro de `backend`, com a `DATABASE_PUBLIC_URL` do PostgreSQL do Railway na variável `DATABASE_URL`:

```bash
python backup.py save                      # cria agenda-AAAA-MM-DD-HHMMSS.zip
python backup.py restore agenda-....zip    # só em banco novo, nunca por cima de um em uso
```

O arquivo tem nome e WhatsApp de clientes. Guarde em lugar seguro e nunca no Git.

## Ligar o Pix de verdade

Tudo na conta Mercado Pago do dono da barbearia, que precisa ter uma chave Pix cadastrada:

1. Em Suas integrações, crie uma aplicação (Checkout API, Orders).
2. Em Webhooks, aponte para `https://SEU-DOMINIO/api/webhooks/mercadopago`, evento **Order**, e copie a assinatura secreta.
3. No Railway: `PAYMENT_PROVIDER=mercadopago`, `MP_ACCESS_TOKEN`, `MP_WEBHOOK_SECRET`, `MP_PAYER_EMAIL`.
4. Para testar antes, use o token de teste com `MP_TEST=true`. O cancelamento de cobrança não funciona com token de teste, então a reserva não paga demora 2 minutos a mais para soltar.
5. Faça uma reserva real de valor baixo, confira o saldo e cancele pelo painel para testar a devolução.

## Demonstração estática no Netlify

A pasta `demo/` tem uma versão do site e do painel que roda sem servidor nem banco. O `netlify.toml` já aponta o Netlify para ela. É uma foto do momento: não muda quando `frontend/` muda.
