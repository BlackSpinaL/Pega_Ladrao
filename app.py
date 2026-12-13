# -*- coding: utf-8 -*-
"""
Keystone Kapers: Duelo Online (Streamlit)

Versão auditada e corrigida. Principais mudanças em relação à versão original:
  * Estado das salas protegido por lock e lido via snapshot (sem race conditions).
  * Todas as ações são validadas no servidor (turno, assento, fase da jogada).
  * Assentos (Policial/Ladrão) por sessão: ninguém assume o personagem do outro.
  * Polling com st.fragment(run_every=...) em vez de time.sleep + st.rerun.
  * Assets carregados com caminho absoluto, redimensionados e com tratamento de erro.
  * Correções de regras (mala do Ladrão, elevador, Ladrão deslocado dentro do elevador).
  * Compatível com Streamlit novo (width="stretch", st.iframe) e antigo.
"""
import base64
import copy
import inspect
import json
import random
import re
import threading
import time
import uuid
from io import BytesIO
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
from PIL import Image, ImageChops

st.set_page_config(page_title="Keystone Kapers: Duelo Online", page_icon="🚔", layout="wide")

# ============================================================================
# CONSTANTES
# ============================================================================
BASE_DIR = Path(__file__).resolve().parent

SCHEMA_VERSION = 2            # mude ao alterar a estrutura do estado (recria salas antigas)
CASA_FINAL = 60
CASAS_ELEVADOR = (8, 23, 38)
DESTINOS_ELEVADOR = {
    8: (("2º Andar (Casa 16)", 16), ("3º Andar (Casa 31)", 31), ("Terraço (Casa 46)", 46)),
    23: (("3º Andar (Casa 31)", 31), ("Terraço (Casa 46)", 46)),
    38: (("Terraço (Casa 46)", 46),),
}
ITENS_INICIAIS = {5: "radio", 12: "bola", 19: "carrinho", 27: "mala",
                  34: "biplano", 42: "dinheiro", 51: "surpresa", 56: "surpresa"}

# Se False, o Policial NÃO pode usar o elevador para "pular" por cima do Ladrão
# e capturá-lo instantaneamente (só pode subir para andares abaixo do Ladrão).
ELEVADOR_PODE_CAPTURAR = False

USA_FRAGMENT = hasattr(st, "fragment")
MAX_SALAS = 200               # limite de salas simultâneas (evita crescimento infinito de memória)
TTL_SALA = 2 * 60 * 60        # sala sem acesso por 2h é removida
TTL_ASSENTO = 20 if USA_FRAGMENT else 120   # segundos sem "sinal de vida" para liberar um assento
INTERVALO_POLL = 2            # segundos entre verificações de mudança na sala
BG_LARGURA_MAX = 1600         # largura máxima do cenário enviado ao navegador

PAPEIS = ("policial", "ladrao")


# ============================================================================
# ASSETS (carregados uma única vez por processo)
# ============================================================================
def _para_data_uri(img, preferir_webp=False, qualidade=85):
    """Converte uma imagem PIL em data URI (WebP quando possível, senão PNG)."""
    if preferir_webp:
        try:
            buf = BytesIO()
            img.save(buf, format="WEBP", quality=qualidade, method=4)
            return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()
        except (KeyError, OSError, ValueError, ImportError):
            pass
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _remover_fundo_branco(img, limite=230):
    """Torna transparente todo pixel com R, G e B acima do limite (sem getdata, que é deprecado)."""
    r, g, b, a = img.split()
    minimo = ImageChops.darker(ImageChops.darker(r, g), b)
    opaco = minimo.point(lambda v: 0 if v > limite else 255)
    img.putalpha(ImageChops.multiply(a, opaco))
    return img


@st.cache_resource(show_spinner="Carregando imagens do jogo...")
def carregar_assets():
    """Retorna {'bg': data_uri, 'ratio': altura/largura, 'sprites': {nome: data_uri}}.

    Exceções (arquivo ausente/corrompido) NÃO são cacheadas: o app tenta de novo no próximo rerun.
    """
    bg = Image.open(BASE_DIR / "cenario.png").convert("RGBA")
    bg.thumbnail((BG_LARGURA_MAX, BG_LARGURA_MAX), Image.Resampling.LANCZOS)
    ratio = bg.height / bg.width
    bg_uri = _para_data_uri(bg, preferir_webp=True)

    sheet = Image.open(BASE_DIR / "sprites.png").convert("RGBA")
    w, h = sheet.size
    col_w, row_h = w // 3, h // 3
    nomes = ("policial", "ladrao", "radio", "mala", "dinheiro", "biplano", "carrinho", "bola", "surpresa")
    sprites = {}
    idx = 0
    for r in range(3):
        for c in range(3):
            crop = sheet.crop((
                c * col_w + int(col_w * 0.25),
                r * row_h + int(row_h * 0.13),
                (c + 1) * col_w - 8,
                (r + 1) * row_h - 8,
            ))
            sprites[nomes[idx]] = _para_data_uri(_remover_fundo_branco(crop))
            idx += 1
    return {"bg": bg_uri, "ratio": ratio, "sprites": sprites}


# ============================================================================
# SALAS (estado compartilhado entre sessões) + LOCK
# ============================================================================
@st.cache_resource
def obter_salas():
    return {}


@st.cache_resource
def obter_lock():
    return threading.RLock()


salas = obter_salas()
LOCK = obter_lock()


def agora():
    return time.time()


def assento_vazio():
    return {"sid": None, "visto": 0.0}


def normalizar_sala(texto):
    """Mantém apenas A-Z, 0-9, _ e -, no máximo 20 caracteres. Nunca retorna vazio."""
    limpo = re.sub(r"[^A-Z0-9_-]", "", (texto or "").strip().upper())[:20]
    return limpo or "SALA1"


def criar_estado(placar=None, assentos=None, versao=0):
    return {
        "schema": SCHEMA_VERSION,
        "p_pos": 1, "l_pos": 9,
        "turno": "policial",
        "passos_restantes": 0,
        "dado_rodada": 0,
        "roll_id": 0,
        "partida_id": uuid.uuid4().hex[:8],
        "decisao_elevador": False,
        "elev": {"policial": False, "ladrao": False},
        "pular": {"policial": False, "ladrao": False},
        "itens": dict(ITENS_INICIAIS),
        "vencedor": None,
        "placar": placar if placar is not None else {"policial": 0, "ladrao": 0},
        "assentos": assentos if assentos is not None else {"policial": assento_vazio(), "ladrao": assento_vazio()},
        "versao": versao,
        "ultimo_acesso": agora(),
        "ultimo_evento": "🚨 Perseguição iniciada! Policial (Casa 1) vs Ladrão (Casa 9).",
    }


def _limpar_salas_inativas():
    """Chamar com LOCK."""
    t = agora()
    for cod in [c for c, e in salas.items() if t - e.get("ultimo_acesso", 0) > TTL_SALA]:
        del salas[cod]


def reivindicar_assentos(estado, sid, papel):
    """Tenta ocupar o(s) assento(s) do papel escolhido. Também renova o 'sinal de vida'.

    Retorna (ok, papel_em_conflito). Chamar com LOCK.
    """
    alvo = PAPEIS if papel == "ambos" else (papel,)
    t = agora()
    for r in alvo:
        a = estado["assentos"][r]
        if a["sid"] not in (None, sid) and (t - a["visto"]) < TTL_ASSENTO:
            return False, r
    for r in alvo:
        estado["assentos"][r] = {"sid": sid, "visto": t}
    for r in PAPEIS:  # trocou de papel: libera o assento que não quer mais
        if r not in alvo and estado["assentos"][r]["sid"] == sid:
            estado["assentos"][r] = assento_vazio()
    return True, None


def papeis_do_sid(estado, sid):
    return {r for r in PAPEIS if estado["assentos"][r]["sid"] == sid}


def liberar_assentos(sala, sid):
    with LOCK:
        estado = salas.get(sala)
        if estado and estado.get("schema") == SCHEMA_VERSION:
            for r in PAPEIS:
                if estado["assentos"][r]["sid"] == sid:
                    estado["assentos"][r] = assento_vazio()


def entrar_na_sala(sala, sid, papel):
    """Cria a sala se preciso, reivindica assentos e devolve (snapshot, ok, conflito).

    O snapshot é uma cópia profunda: a interface nunca lê o dicionário vivo
    enquanto outra sessão o modifica.
    """
    with LOCK:
        _limpar_salas_inativas()
        estado = salas.get(sala)
        if estado is None or estado.get("schema") != SCHEMA_VERSION:
            if estado is None and len(salas) >= MAX_SALAS:
                return None, False, None
            salas[sala] = criar_estado()
            estado = salas[sala]
        ok, conflito = reivindicar_assentos(estado, sid, papel)
        estado["ultimo_acesso"] = agora()
        return copy.deepcopy(estado), ok, conflito


def resetar_sala(sala, manter_placar=False):
    with LOCK:
        antigo = salas.get(sala)
        placar = antigo["placar"] if (manter_placar and antigo) else None
        assentos = antigo["assentos"] if antigo else None
        versao = (antigo["versao"] + 1) if antigo else 0
        salas[sala] = criar_estado(placar=placar, assentos=assentos, versao=versao)


def pode_reiniciar(estado, sid):
    """Só quem tem assento reinicia; durante a partida, apenas se controla os dois
    personagens ou se o adversário está ausente."""
    meus = papeis_do_sid(estado, sid)
    if not meus:
        return False
    if estado["vencedor"] is not None or len(meus) == 2:
        return True
    t = agora()
    for r in PAPEIS:
        if r not in meus:
            a = estado["assentos"][r]
            if a["sid"] is None or (t - a["visto"]) >= TTL_ASSENTO:
                return True
    return False


# ============================================================================
# REGRAS DO JOGO (operam sobre o estado vivo; chamar com LOCK)
# ============================================================================
def nome_jogador(jogador):
    return "Policial" if jogador == "policial" else "Ladrão"


def outro_de(jogador):
    return "ladrao" if jogador == "policial" else "policial"


def chave_pos(jogador):
    return "p_pos" if jogador == "policial" else "l_pos"


def mover_ladrao(estado, delta):
    """Move o Ladrão respeitando os limites do tabuleiro (1..60).

    Se ele estava dentro do elevador, é retirado de lá: o deslocamento por efeito de item
    invalidaria a casa do elevador.
    """
    estado["l_pos"] = max(1, min(CASA_FINAL, estado["l_pos"] + delta))
    estado["elev"]["ladrao"] = False


def encerrar_partida(estado, vencedor, evento):
    estado["vencedor"] = vencedor
    estado["placar"][vencedor] += 1
    estado["ultimo_evento"] = evento
    estado["passos_restantes"] = 0
    estado["decisao_elevador"] = False
    estado["elev"] = {"policial": False, "ladrao": False}


def passar_turno(estado, jogador):
    if estado["vencedor"] is not None:  # idempotente: nunca pontua duas vezes
        return
    outro = outro_de(jogador)
    if estado["p_pos"] >= estado["l_pos"]:
        encerrar_partida(estado, "policial", "🚔 CAPTURADO! Policial prendeu Ladrão Hooligan!")
    elif estado["l_pos"] >= CASA_FINAL:
        estado["l_pos"] = CASA_FINAL
        encerrar_partida(estado, "ladrao", "🏃 FUGA! Ladrão Hooligan escapou pelo terraço!")
    elif estado["pular"][outro]:
        estado["pular"][outro] = False
        estado["ultimo_evento"] = f"⏭️ {nome_jogador(outro)} perdeu a vez por causa do obstáculo!"
    else:
        estado["turno"] = outro


def aplicar_item(estado, jogador, pos):
    item = estado["itens"].get(pos)
    if item is None:
        return
    d = estado["dado_rodada"]
    nome = nome_jogador(jogador)
    policial = jogador == "policial"

    if item == "radio":
        if policial:
            estado["p_pos"] = min(CASA_FINAL, estado["p_pos"] + d)
            estado["ultimo_evento"] = f"📻 RÁDIO! Policial ganhou reforço e avançou +{d} casas!"
    elif item == "mala":
        del estado["itens"][pos]  # a mala some para quem pegar primeiro (regra da tela)
        if policial:
            mover_ladrao(estado, -d)
            estado["ultimo_evento"] = f"💼 MALA! Ladrão recuou -{d} casas!"
        else:
            estado["ultimo_evento"] = "💼 Ladrão pegou a mala roubada e o item sumiu!"
    elif item == "dinheiro":
        del estado["itens"][pos]
        if policial:
            estado["pular"]["ladrao"] = True
            estado["ultimo_evento"] = "💰 DINHEIRO! Ladrão perdeu a próxima rodada!"
        else:
            mover_ladrao(estado, 2)
            estado["ultimo_evento"] = "💰 Ladrão pegou o dinheiro (+2 casas)!"
    elif item == "biplano":
        if policial:
            estado["p_pos"] = max(1, estado["p_pos"] - d)
            estado["ultimo_evento"] = f"✈️ BIPLANO! Policial recuou -{d} casas!"
        else:
            mover_ladrao(estado, 2)
            estado["ultimo_evento"] = "✈️ Biplano deu cobertura a Ladrão (+2 casas)!"
    elif item == "carrinho":
        if policial:
            mover_ladrao(estado, d)
            estado["ultimo_evento"] = f"🛒 CARRINHO! Policial tropeçou e Ladrão avançou +{d}!"
        else:
            mover_ladrao(estado, 4)
            estado["ultimo_evento"] = "🛒 Ladrão deslizou no carrinho (+4 casas)!"
    elif item == "bola":
        estado["pular"][jogador] = True
        estado["ultimo_evento"] = f"🏐 BOLA DE PRAIA! {nome} perdeu a próxima rodada!"
    elif item == "surpresa":
        del estado["itens"][pos]
        sorte = random.choice((True, False))
        if policial:
            estado["p_pos"] = min(CASA_FINAL, estado["p_pos"] + 4) if sorte else max(1, estado["p_pos"] - 3)
            estado["ultimo_evento"] = "❓ SORTE! Policial +4 casas!" if sorte else "❓ AZAR! Policial -3 casas!"
        elif sorte:
            mover_ladrao(estado, 3)
            estado["ultimo_evento"] = "❓ SORTE! Ladrão +3 casas!"
        else:
            estado["pular"]["ladrao"] = True
            estado["ultimo_evento"] = "❓ AZAR! Ladrão perdeu 1 turno!"


def finalizar_turno_casa(estado, jogador):
    """Resolve a casa onde o jogador parou (elevador ou item) e passa o turno."""
    nome = nome_jogador(jogador)
    pos = estado[chave_pos(jogador)]
    estado["passos_restantes"] = 0
    estado["ultimo_evento"] = f"🏁 {nome} parou na Casa {pos}."

    if estado["p_pos"] < estado["l_pos"] < CASA_FINAL:  # só resolve a casa se a partida continua
        if pos in CASAS_ELEVADOR:
            estado["decisao_elevador"] = True
            estado["ultimo_evento"] = f"🛗 {nome} chegou na porta do Elevador (Casa {pos})! Escolha se deseja entrar."
            return
        aplicar_item(estado, jogador, pos)

    passar_turno(estado, jogador)


def destinos_elevador(estado, jogador):
    """Destinos válidos a partir da casa atual. Sem captura por 'salto' se a flag estiver desligada."""
    pos = estado[chave_pos(jogador)]
    opcoes = DESTINOS_ELEVADOR.get(pos, ())
    if jogador == "policial" and not ELEVADOR_PODE_CAPTURAR:
        opcoes = tuple(o for o in opcoes if o[1] < estado["l_pos"])
    return opcoes


# ============================================================================
# AÇÕES (validadas no servidor, atômicas, com versão incrementada)
# ============================================================================
def _pode_agir(estado, sid):
    return (
        estado is not None
        and estado.get("schema") == SCHEMA_VERSION
        and estado["vencedor"] is None
        and estado["assentos"][estado["turno"]]["sid"] == sid
    )


def _bump(estado):
    estado["versao"] += 1
    estado["ultimo_acesso"] = agora()


def acao_rolar(sala, sid):
    with LOCK:
        e = salas.get(sala)
        if not _pode_agir(e, sid):
            return False
        vez = e["turno"]
        if e["decisao_elevador"] or e["passos_restantes"] > 0 or e["elev"][vez]:
            return False
        d = random.randint(1, 6)
        e["roll_id"] += 1
        e["dado_rodada"] = d
        e["passos_restantes"] = d
        e["ultimo_evento"] = f"🎲 {nome_jogador(vez)} tirou {d}! Use as setas direcionais para andar."
        _bump(e)
        return True


def acao_andar(sala, sid, tudo=False):
    """Anda 1 casa (botão 'Dar 1 Pulo') ou todas as casas restantes (sincronização do teclado)."""
    with LOCK:
        e = salas.get(sala)
        if not _pode_agir(e, sid):
            return False
        vez = e["turno"]
        if e["decisao_elevador"] or e["elev"][vez] or e["passos_restantes"] <= 0:
            return False
        chave = chave_pos(vez)
        n = e["passos_restantes"] if tudo else 1
        e[chave] = min(CASA_FINAL, e[chave] + n)
        e["passos_restantes"] -= n
        if (e["passos_restantes"] <= 0 or e[chave] >= CASA_FINAL
                or (vez == "policial" and e["p_pos"] >= e["l_pos"])):
            finalizar_turno_casa(e, vez)
        _bump(e)
        return True


def acao_elevador_decidir(sala, sid, entrar):
    with LOCK:
        e = salas.get(sala)
        if not _pode_agir(e, sid) or not e["decisao_elevador"]:
            return False
        vez = e["turno"]
        nome = nome_jogador(vez)
        e["decisao_elevador"] = False
        if entrar:
            e["elev"][vez] = True
            e["ultimo_evento"] = f"🛗 {nome} entrou no Elevador! Poderá escolher o andar na próxima rodada."
        else:
            e["ultimo_evento"] = f"🏃 {nome} decidiu não usar o elevador."
        passar_turno(e, vez)
        _bump(e)
        return True


def acao_elevador_subir(sala, sid, casa_destino):
    with LOCK:
        e = salas.get(sala)
        if not _pode_agir(e, sid):
            return False
        vez = e["turno"]
        if not e["elev"][vez] or e["decisao_elevador"] or e["passos_restantes"] != 0:
            return False
        rotulos = {casa: rot for rot, casa in destinos_elevador(e, vez)}
        if casa_destino not in rotulos:
            return False
        e["elev"][vez] = False
        e[chave_pos(vez)] = casa_destino
        e["ultimo_evento"] = f"🛗 {nome_jogador(vez)} usou o Elevador e subiu para {rotulos[casa_destino]}!"
        passar_turno(e, vez)
        _bump(e)
        return True


def acao_elevador_sair(sala, sid):
    with LOCK:
        e = salas.get(sala)
        if not _pode_agir(e, sid):
            return False
        vez = e["turno"]
        if not e["elev"][vez] or e["decisao_elevador"] or e["passos_restantes"] != 0:
            return False
        e["elev"][vez] = False
        e["ultimo_evento"] = f"🚪 {nome_jogador(vez)} saiu do Elevador sem subir."
        passar_turno(e, vez)
        _bump(e)
        return True


def acao_nova_partida(sala, sid):
    with LOCK:
        e = salas.get(sala)
        if e is None or e.get("schema") != SCHEMA_VERSION or not pode_reiniciar(e, sid):
            return False
        resetar_sala(sala, manter_placar=True)
        return True


# ============================================================================
# ======================== INTERFACE (Streamlit) =============================
# ============================================================================
def _largura_total_botao():
    """Streamlit novo usa width='stretch'; versões antigas usam use_container_width=True."""
    try:
        if "width" in inspect.signature(st.button).parameters:
            return {"width": "stretch"}
    except (TypeError, ValueError):
        pass
    return {"use_container_width": True}


BTN_FULL = _largura_total_botao()


def mostrar_html(html, altura):
    """st.iframe (Streamlit novo) com fallback para components.html (versões antigas)."""
    html = html.strip()
    if hasattr(st, "iframe"):
        st.iframe(html, height=altura)
    else:
        components.html(html, height=altura)


def checar_mudancas(sala, versao_vista, sid, papel, tinha_assento):
    """True se a tela precisa ser recarregada. Também renova o 'sinal de vida' do assento."""
    with LOCK:
        estado = salas.get(sala)
        if estado is None or estado.get("schema") != SCHEMA_VERSION:
            return True
        if estado["versao"] != versao_vista:
            return True
        ok, _ = reivindicar_assentos(estado, sid, papel)
        estado["ultimo_acesso"] = agora()
        return ok != tinha_assento


if USA_FRAGMENT:
    @st.fragment(run_every=INTERVALO_POLL)
    def vigiar_sala(sala, versao_vista, sid, papel, tinha_assento):
        # Só este pequeno trecho reexecuta a cada INTERVALO_POLL segundos.
        # O app inteiro só reroda quando algo realmente mudou.
        if checar_mudancas(sala, versao_vista, sid, papel, tinha_assento):
            st.rerun()


# --- Sessão e sala -----------------------------------------------------------
if "sid" not in st.session_state:
    st.session_state["sid"] = uuid.uuid4().hex
sid = st.session_state["sid"]

try:
    ASSETS = carregar_assets()
except (OSError, ValueError):
    st.error("Não foi possível carregar as imagens do jogo. "
             "Confirme que `cenario.png` e `sprites.png` estão na mesma pasta do `app.py`.")
    st.stop()

st.sidebar.title("🕹️ Sala Online")
sala = normalizar_sala(st.sidebar.text_input("Código da Sala:", value="SALA1", max_chars=20))
st.sidebar.caption(f"Sala ativa: **{sala}**")
papel = st.sidebar.radio(
    "Seu Personagem:",
    ("ambos", "policial", "ladrao"),
    format_func=lambda x: {
        "ambos": "Modo Teste (Controlar Ambos)",
        "policial": "👮 Keystone Policial (Policial)",
        "ladrao": "🦹 Ladrão Hooligan (Ladrão)",
    }[x],
)

sala_anterior = st.session_state.get("sala_ativa")
if sala_anterior and sala_anterior != sala:
    liberar_assentos(sala_anterior, sid)
st.session_state["sala_ativa"] = sala

estado, assento_ok, conflito = entrar_na_sala(sala, sid, papel)
if estado is None:
    st.error("O servidor atingiu o limite de salas simultâneas. Tente novamente em alguns minutos "
             "ou entre em uma sala existente.")
    st.stop()

meus_papeis = papeis_do_sid(estado, sid)
if not assento_ok:
    nome_conf = "Policial" if conflito == "policial" else "Ladrão"
    st.sidebar.error(f"⚠️ O personagem **{nome_conf}** já está ocupado por outro jogador nesta sala. "
                     "Você está como espectador.")
elif meus_papeis:
    st.sidebar.success("Você controla: " + " e ".join(nome_jogador(r) for r in PAPEIS if r in meus_papeis))

st.sidebar.divider()
c1, c2 = st.sidebar.columns(2)
c1.metric("👮 Policial", estado["placar"]["policial"])
c2.metric("🦹 Ladrão", estado["placar"]["ladrao"])

reiniciar_ok = pode_reiniciar(estado, sid)
if st.sidebar.button("🔄 Nova Partida", key="btn_nova", disabled=not reiniciar_ok,
                     help="Disponível ao fim da partida, no modo teste ou se o adversário saiu.",
                     **BTN_FULL):
    if acao_nova_partida(sala, sid):
        st.rerun()

# --- Dados da rodada (tudo vem do snapshot) ---------------------------------
vez = estado["turno"]
pode_jogar = (vez in meus_papeis) and (estado["vencedor"] is None)

dados = {
    "bg": ASSETS["bg"], "sprites": ASSETS["sprites"],
    "p_pos": estado["p_pos"], "l_pos": estado["l_pos"],
    "itens": estado["itens"], "passos": estado["passos_restantes"],
    "vez": vez, "pode_andar": bool(pode_jogar and estado["passos_restantes"] > 0),
}
# "</" escapado para que nenhum conteúdo feche a tag <script> por acidente.
dados_js = json.dumps(dados, separators=(",", ":")).replace("</", "<\\/")
altura_tabuleiro = max(300, min(900, int(1100 * ASSETS["ratio"]) + 10))

html_tabuleiro = f"""
<div id="game-wrap" tabindex="0" style="position:relative; width:100%; max-width:1100px; margin:auto; font-family:sans-serif; outline:none;">
  <img id="bg" alt="Cenário do prédio" style="width:100%; border-radius:10px; display:block;" />
  <div id="layer" style="position:absolute; top:0; left:0; width:100%; height:100%; pointer-events:none;"></div>
  <div id="hud-msg" style="display:none; position:absolute; top:12px; left:50%; transform:translateX(-50%); background:rgba(0,0,0,0.88); color:#ffd700; padding:10px 22px; border-radius:12px; font-size:18px; font-weight:bold; border:2px solid #ffd700; z-index:30; text-align:center;"></div>
</div>
<script>
const data = {dados_js};
const bgImg = document.getElementById("bg");
bgImg.src = data.bg;
const layer = document.getElementById("layer");
const wrap = document.getElementById("game-wrap");
const hud = document.getElementById("hud-msg");

function ajustarAltura() {{
  try {{
    const h = Math.ceil(wrap.getBoundingClientRect().height) + 8;
    if (window.frameElement && h > 50) window.frameElement.style.height = h + "px";
  }} catch (e) {{}}
}}
bgImg.addEventListener("load", ajustarAltura);
window.addEventListener("resize", ajustarAltura);

function getCoord(casa) {{
  casa = Math.max(1, Math.min(60, casa));
  if (casa === 14) return {{x: 16.5, y: 71.0, dir: -1}};
  if (casa === 15) return {{x: 11.5, y: 63.5, dir: -1}};
  if (casa === 29) return {{x: 82.0, y: 49.0, dir: 1}};
  if (casa === 30) return {{x: 87.5, y: 41.5, dir: 1}};
  if (casa === 44) return {{x: 16.5, y: 27.5, dir: -1}};
  if (casa === 45) return {{x: 11.5, y: 20.5, dir: -1}};

  const andar = Math.floor((casa - 1) / 15);
  const pos = (casa - 1) % 15;
  const yList = new Array(79, 57, 35, 15);
  const y = yList[andar];
  const indoEsquerda = (andar === 0 || andar === 2);

  if (andar < 3) {{
    let x;
    if (pos === 7) {{
      x = 50.0;
    }} else if (indoEsquerda) {{
      x = pos < 7 ? (89.0 - (pos / 6) * 32.5) : (43.5 - ((pos - 8) / 5) * 23.0);
    }} else {{
      x = pos < 7 ? (13.0 + (pos / 6) * 30.5) : (56.5 + ((pos - 8) / 5) * 20.0);
    }}
    return {{x, y, dir: indoEsquerda ? -1 : 1}};
  }}

  const x = 13 + (pos / 14) * 76;
  return {{x, y, dir: 1}};
}}

for (let c = 1; c <= 60; c++) {{
  const pt = getCoord(c);
  const dot = document.createElement("div");
  const elev = (c === 8 || c === 23 || c === 38);
  dot.innerText = c;
  dot.style.cssText = `position:absolute; left:${{pt.x}}%; top:${{pt.y + 4}}%; transform:translate(-50%,-50%); width:22px; height:22px; border-radius:50%; background:${{elev ? '#ffd700' : 'rgba(255,255,255,0.92)'}}; color:#000; font-size:11px; font-weight:bold; display:flex; align-items:center; justify-content:center; border:2px solid #111; box-shadow:0 1px 3px rgba(0,0,0,0.6);`;
  layer.appendChild(dot);
}}

for (const [casa, tipo] of Object.entries(data.itens)) {{
  const src = data.sprites[tipo];
  if (!src) continue;
  const pt = getCoord(parseInt(casa, 10));
  const img = document.createElement("img");
  img.src = src;
  img.style.cssText = `position:absolute; left:${{pt.x}}%; top:${{pt.y - 1}}%; transform:translate(-50%,-50%); width:4.2%; z-index:5;`;
  layer.appendChild(img);
}}

function criarChar(tipo, casa, offset) {{
  const pt = getCoord(casa);
  const img = document.createElement("img");
  img.src = data.sprites[tipo];
  img.style.cssText = `position:absolute; left:calc(${{pt.x}}% + ${{offset}}px); top:${{pt.y - 2}}%; transform:translate(-50%,-50%) scaleX(${{pt.dir}}); width:5.8%; z-index:10; transition: left 0.2s ease, top 0.16s cubic-bezier(0.2, 1.8, 0.4, 1);`;
  layer.appendChild(img);
  return img;
}}

const elL = criarChar("ladrao", data.l_pos, 6);
const elP = criarChar("policial", data.p_pos, -6);

let passosRest = data.passos;
let casaAtual = data.vez === "policial" ? data.p_pos : data.l_pos;
let finalizando = false;
const elAtivo = data.vez === "policial" ? elP : elL;
const offsetAtivo = data.vez === "policial" ? -6 : 6;

function proximaSeta(casa) {{
  if (casa === 13 || casa === 14 || casa === 15 || casa === 28 || casa === 29 || casa === 30 || casa === 43 || casa === 44 || casa === 45) return "ArrowUp";
  const andar = Math.floor((casa - 1) / 15);
  return (andar === 0 || andar === 2) ? "ArrowLeft" : "ArrowRight";
}}

function atualizarHud() {{
  if (!data.pode_andar || passosRest <= 0) {{ hud.style.display = "none"; return; }}
  const seta = proximaSeta(casaAtual);
  const icone = seta === "ArrowLeft" ? "⬅️ Esquerda" : (seta === "ArrowRight" ? "➡️ Direita" : "⬆️ Subir Escada");
  hud.style.display = "block";
  hud.innerText = `Passos restantes: ${{passosRest}} | Aperte ${{icone}} no teclado!`;
}}

function finalizarAuto() {{
  if (finalizando) return;
  finalizando = true;
  hud.style.display = "block";
  hud.innerText = "Passando a vez...";
  setTimeout(() => {{
    try {{
      const btns = window.parent.document.querySelectorAll("button");
      for (const b of btns) {{
        if (b.textContent && b.textContent.indexOf("Concluir movimento") !== -1) {{
          b.click();
          break;
        }}
      }}
    }} catch (e) {{}}
  }}, 350);
}}

function darUmPasso(tecla) {{
  if (!data.pode_andar || passosRest <= 0 || finalizando) return;
  const esperada = proximaSeta(casaAtual);
  if (tecla !== esperada) return;
  passosRest--;
  casaAtual = Math.min(60, casaAtual + 1);
  const pt = getCoord(casaAtual);
  elAtivo.style.left = `calc(${{pt.x}}% + ${{offsetAtivo}}px)`;
  elAtivo.style.transform = `translate(-50%,-50%) scaleX(${{pt.dir}})`;
  elAtivo.style.top = `${{pt.y - 7}}%`;
  setTimeout(() => {{ elAtivo.style.top = `${{pt.y - 2}}%`; }}, 140);
  atualizarHud();
  if (passosRest === 0 || casaAtual === 60 || (data.vez === "policial" && casaAtual >= data.l_pos)) {{
    finalizarAuto();
  }}
}}

if (data.pode_andar) {{
  atualizarHud();
  wrap.focus();
  window.addEventListener("keydown", (e) => {{
    if (e.key === "ArrowLeft" || e.key === "ArrowRight" || e.key === "ArrowUp") {{
      e.preventDefault();
      darUmPasso(e.key);
    }}
  }});
}}
</script>
"""

mostrar_html(html_tabuleiro, altura_tabuleiro)

# --- Painel de controles ------------------------------------------------------
col1, col2 = st.columns((1, 1.3))
with col1:
    st.subheader("🎮 Controles da Partida")
    st.info(estado["ultimo_evento"])
    st.write(f"**Posição:** 👮 Policial: Casa `{estado['p_pos']}` | 🦹 Ladrão: Casa `{estado['l_pos']}`")

    nome_vez = "👮 Policial" if vez == "policial" else "🦹 Ladrão"
    no_elev = estado["elev"][vez]
    pode_clicar_dado = (pode_jogar and (not estado["decisao_elevador"])
                        and (estado["passos_restantes"] == 0) and (not no_elev))

    # Dado visual clicável (oculto enquanto o jogador está dentro do elevador)
    if not no_elev:
        cor_borda = "#00ff88" if pode_clicar_dado else "#444"
        cor_texto = "#00ff88" if pode_clicar_dado else "#ffd700"
        cursor = "pointer" if pode_clicar_dado else "default"
        sombra = "0 0 18px rgba(0,255,136,0.35)" if pode_clicar_dado else "none"
        texto_dado = "👆 CLIQUE NO DADO PARA ROLAR (1-6)!" if pode_clicar_dado else "ÚLTIMO NÚMERO SORTEADO"
        valor_dado = estado["dado_rodada"] if estado["roll_id"] > 0 else "🎲"
        chave_rolagem = f"{sala}:{estado['partida_id']}:{estado['roll_id']}"
        pode_clicar_js = "true" if pode_clicar_dado else "false"

        dado_html = f"""
        <div id="dice-card" style="display:flex; flex-direction:column; align-items:center; justify-content:center; background:#181825; padding:16px; border-radius:16px; border:3px solid {cor_borda}; cursor:{cursor}; box-shadow:{sombra};">
          <div id="dice-box" style="width:92px; height:92px; background:linear-gradient(145deg, #ffffff, #e6e6e6); border-radius:18px; display:flex; align-items:center; justify-content:center; font-size:52px; font-weight:900; color:#111; box-shadow:0 8px 20px rgba(0,0,0,0.6); user-select:none;">
            {valor_dado}
          </div>
          <div style="color:{cor_texto}; font-size:14px; font-weight:bold; margin-top:10px; text-align:center;">
            {texto_dado}
          </div>
        </div>
        <style>
          @keyframes spinDice {{
            0% {{ transform: rotate(0deg) scale(1); }}
            35% {{ transform: rotate(180deg) scale(1.22); background:#ffe066; }}
            70% {{ transform: rotate(320deg) scale(1.1); background:#fff3b0; }}
            100% {{ transform: rotate(360deg) scale(1); }}
          }}
          @keyframes pulseBorder {{
            0% {{ transform: scale(1); }}
            50% {{ transform: scale(1.03); }}
            100% {{ transform: scale(1); }}
          }}
          .rolling {{ animation: spinDice 0.6s ease-out; }}
          .ready {{ animation: pulseBorder 1.4s infinite ease-in-out; }}
        </style>
        <script>
          const rollId = {estado['roll_id']};
          const rollKey = {json.dumps(chave_rolagem)};
          const finalVal = {estado['dado_rodada']};
          const canClick = {pode_clicar_js};
          const box = document.getElementById("dice-box");
          const card = document.getElementById("dice-card");

          if (canClick) {{
            card.classList.add("ready");
            card.onclick = () => {{
              try {{
                const btns = window.parent.document.querySelectorAll("button");
                for (const b of btns) {{
                  if (b.textContent && b.textContent.indexOf("Rolar Dado") !== -1) {{
                    b.click();
                    break;
                  }}
                }}
              }} catch (e) {{}}
            }};
          }}

          let jaAnimado = null;
          try {{ jaAnimado = sessionStorage.getItem("lastRoll"); }} catch (e) {{}}
          if (rollId > 0 && jaAnimado !== rollKey) {{
            try {{ sessionStorage.setItem("lastRoll", rollKey); }} catch (e) {{}}
            box.classList.add("rolling");
            let ticks = 0;
            const iv = setInterval(() => {{
              box.innerText = Math.floor(Math.random() * 6) + 1;
              ticks++;
              if (ticks > 10) {{
                clearInterval(iv);
                box.innerText = finalVal;
              }}
            }}, 55);
          }}
        </script>
        """
        mostrar_html(dado_html, 165)

    if estado["vencedor"]:
        st.success("🎉 Policial prendeu o ladrão!" if estado["vencedor"] == "policial"
                   else "🚨 Ladrão escapou pelo terraço!")
        if reiniciar_ok:
            st.caption("Use **🔄 Nova Partida** na barra lateral para jogar de novo.")
    elif pode_jogar:
        if estado["decisao_elevador"]:
            st.warning(f"🛗 **{nome_vez}** está na porta do Elevador! O que deseja fazer?")
            ce1, ce2 = st.columns(2)
            if ce1.button("🛗 Entrar no Elevador", key="elev_entrar", type="primary", **BTN_FULL):
                acao_elevador_decidir(sala, sid, True)
                st.rerun()
            if ce2.button("🏃 Continuar a Pé (Ignorar)", key="elev_ignorar", **BTN_FULL):
                acao_elevador_decidir(sala, sid, False)
                st.rerun()
        elif estado["passos_restantes"] == 0:
            if no_elev:
                pos_atual = estado[chave_pos(vez)]
                st.info(f"🛗 **{nome_vez}** está dentro do Elevador (Casa {pos_atual})! "
                        "Escolha para qual andar deseja subir:")
                opcoes = destinos_elevador(estado, vez)
                if opcoes:
                    cols_elev = st.columns(len(opcoes))
                    for idx_op, (label_op, casa_dest) in enumerate(opcoes):
                        if cols_elev[idx_op].button(f"⬆️ {label_op}", key=f"elev_dest_{casa_dest}",
                                                    type="primary", **BTN_FULL):
                            acao_elevador_subir(sala, sid, casa_dest)
                            st.rerun()
                else:
                    st.warning("Subir agora faria o Policial passar direto pelo Ladrão, o que não é permitido "
                               "pelo elevador. Saia do elevador e continue a perseguição.")
                if st.button("🚪 Sair do Elevador (passar a vez)", key="elev_sair", **BTN_FULL):
                    acao_elevador_sair(sala, sid)
                    st.rerun()
            else:
                if st.button(f"🎲 Rolar Dado (1-6) — {nome_vez}", key="btn_rolar", type="primary", **BTN_FULL):
                    acao_rolar(sala, sid)
                    st.rerun()
        else:
            st.info(f"⌨️ Clique na imagem acima e use as **setas do teclado** (⬅️ ➡️ ⬆️) para dar "
                    f"**{estado['passos_restantes']}** passos!")
            if st.button("🦘 Dar 1 Pulo (Celular/Mouse)", key="btn_pulo", **BTN_FULL):
                acao_andar(sala, sid, tudo=False)
                st.rerun()
            # O JavaScript do tabuleiro clica neste botão ao terminar de andar com o teclado.
            if st.button("⏩ Concluir movimento (andar tudo de uma vez)", key="btn_concluir", **BTN_FULL):
                acao_andar(sala, sid, tudo=True)
                st.rerun()
    elif not meus_papeis:
        st.warning("👀 Você está assistindo esta sala como espectador.")
    else:
        st.warning("⏳ Aguardando jogada do outro jogador...")

with col2:
    st.subheader("📖 Regras & Poderes dos Objetos")
    st.write("• **Objetivo:** 👮 Policial prende Ladrão se cair na mesma casa ou ultrapassar. 🦹 Ladrão vence ao chegar na Casa 60.")
    st.write("• **Movimentação:** 1º e 3º andar vão da Direita → Esquerda; 2º andar e Terraço vão da Esquerda → Direita.")
    st.write("• **🛗 Elevador (Casas 8, 23, 38):** Se escolher entrar, na rodada seguinte você escolhe subir direto para o início dos andares acima (Casas 16, 31 ou 46)."
             + ("" if ELEVADOR_PODE_CAPTURAR else " O Policial não pode usar o elevador para saltar por cima do Ladrão."))
    st.write("• **📻 Rádio Antigo (Casa 5):** Policial aciona reforços e avança +dado extra.")
    st.write("• **🏐 Bola de Praia (Casa 12):** Quem cair escorrega e perde 1 rodada.")
    st.write("• **🛒 Carrinho (Casa 19):** Se Policial cair, Ladrão ganha +dado; se Ladrão cair, desliza +4 casas.")
    st.write("• **💼 Mala Roubada (Casa 27):** Se Policial pegar, Ladrão recua -dado; se Ladrão pegar, o item some.")
    st.write("• **✈️ Biplano (Casa 34):** Se Policial cair, recua -dado; se Ladrão cair, avança +2 casas.")
    st.write("• **💰 Saco de Dinheiro (Casa 42):** Se Policial pegar, Ladrão perde 1 rodada; se Ladrão pegar, avança +2 casas.")
    st.write("• **❓ Bloco Surpresa (Casas 51, 56):** Sorte ou azar aleatório na reta final do Terraço!")

# --- Sincronização entre jogadores (por último, para a tela inteira renderizar antes) ---
if USA_FRAGMENT:
    vigiar_sala(sala, estado["versao"], sid, papel, assento_ok)
elif not pode_jogar:
    # Fallback para Streamlit antigo (sem st.fragment): reroda a página inteira.
    time.sleep(INTERVALO_POLL)
    st.rerun()
