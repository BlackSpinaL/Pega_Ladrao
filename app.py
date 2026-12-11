import streamlit as st
import random
import time
from PIL import Image, ImageDraw

st.set_page_config(page_title="Keystone Kapers: Duelo Online", page_icon="🚔", layout="wide")

@st.cache_resource
def carregar_assets():
    bg = Image.open("cenario.png").convert("RGBA")
    sheet = Image.open("sprites.png").convert("RGBA")
    w, h = sheet.size
    col_w = w // 3
    row_h = h // 3
    nomes = ("policial", "ladrao", "radio", "mala", "dinheiro", "biplano", "carrinho", "bola", "surpresa")
    sprites = {}
    idx = 0
    for r in range(3):
        for c in range(3):
            left = c * col_w + int(col_w * 0.24)
            top = r * row_h + int(row_h * 0.12)
            right = (c + 1) * col_w - int(col_w * 0.05)
            bottom = (r + 1) * row_h - int(row_h * 0.05)
            crop = sheet.crop((left, top, right, bottom))
            datas = crop.getdata()
            new_data = []
            for item in datas:
                if item[0] > 230 and item[1] > 230 and item[2] > 230:
                    new_data.append((255, 255, 255, 0))
                else:
                    new_data.append(item)
            crop.putdata(new_data)
            tamanho = (74, 74) if nomes[idx] in ("policial", "ladrao") else (52, 52)
            sprites[nomes[idx]] = crop.resize(tamanho, Image.Resampling.LANCZOS)
            idx += 1
    return bg, sprites

def obter_coordenadas(casa, w, h):
    casa = max(1, min(60, casa))
    andar = (casa - 1) // 15
    pos_no_andar = (casa - 1) % 15
    y_andares = (0.79, 0.57, 0.35, 0.15)
    y = int(h * y_andares[andar])
    if andar in (0, 2):
        x_pct = 0.89 - (pos_no_andar / 14.0) * 0.80
    else:
        x_pct = 0.09 + (pos_no_andar / 14.0) * 0.80
    x = int(w * x_pct)
    return x, y
@st.cache_resource
def obter_servidor_salas():
    return {}
salas = obter_servidor_salas()
def criar_ou_resetar_sala(codigo_sala, manter_placar=False):
    placar_atual = salas[codigo_sala]["placar"] if (manter_placar and codigo_sala in salas) else {"policial": 0, "ladrao": 0}
    salas[codigo_sala] = {
        "policial_pos": 1,
        "ladrao_pos": 9,
        "turno": "policial",
        "policial_elevador": False,
        "ladrao_elevador": False,
        "pular_turno": {"policial": False, "ladrao": False},
        "itens": {
            5: "radio",
            12: "bola",
            19: "carrinho",
            27: "mala",
            34: "biplano",
            42: "dinheiro",
            51: "surpresa",
            56: "surpresa"
        },
        "vencedor": None,
        "placar": placar_atual,
        "log": ["A perseguição começou no Emporium de Southwick! Kelly (Casa 1) vs Harry (Casa 9)."]
    }
def registrar_log(estado, texto):
    estado["log"].insert(0, texto)
    if len(estado["log"]) > 8:
        estado["log"].pop()
def checar_vitoria(estado):
    if estado["policial_pos"] >= estado["ladrao_pos"]:
        estado["vencedor"] = "policial"
        estado["placar"]["policial"] += 1
        registrar_log(estado, "CAPTURADO! Keystone Kelly prendeu Harry Hooligan!")
        return True
    if estado["ladrao_pos"] >= 60:
        estado["ladrao_pos"] = 60
        estado["vencedor"] = "ladrao"
        estado["placar"]["ladrao"] += 1
        registrar_log(estado, "FUGA! Harry Hooligan escapou pelo terraço!")
        return True
    return False
def renderizar_tabuleiro(estado, bg, sprites, pos_p_override=None, pos_l_override=None):
    img = bg.copy()
    w, h = img.size
    draw = ImageDraw.Draw(img)
    for c in range(1, 61):
        cx, cy = obter_coordenadas(c, w, h)
        eh_elev = c in (8, 23, 38)
        cor_fundo = (255, 215, 0, 240) if eh_elev else (255, 255, 255, 220)
        cor_texto = (0, 0, 0, 255)
        raio = 13
        draw.ellipse((cx - raio, cy + 28 - raio, cx + raio, cy + 28 + raio), fill=cor_fundo, outline=(20, 20, 20, 255), width=2)
        texto = str(c)
        offset_x = -6 if c >= 10 else -3
        draw.text((cx + offset_x, cy + 22), texto, fill=cor_texto)
    for casa, tipo in estado["itens"].items():
        ix, iy = obter_coordenadas(casa, w, h)
        sp = sprites[tipo]
        img.paste(sp, (ix - sp.width // 2, iy - sp.height // 2 - 4), sp)
    pos_l = pos_l_override if pos_l_override is not None else estado["ladrao_pos"]
    lx, ly = obter_coordenadas(pos_l, w, h)
    sp_l = sprites["ladrao"]
    img.paste(sp_l, (lx - sp_l.width // 2, ly - sp_l.height // 2 - 12), sp_l)
    pos_p = pos_p_override if pos_p_override is not None else estado["policial_pos"]
    px, py = obter_coordenadas(pos_p, w, h)
    sp_p = sprites["policial"]
    img.paste(sp_p, (px - sp_p.width // 2 - 8, py - sp_p.height // 2 - 12), sp_p)
    return img
def animar_movimento(estado, jogador, inicio, fim, placeholder_img, bg, sprites):
    passo = 1 if fim >= inicio else -1
    for casa_temp in range(inicio + passo, fim + passo, passo):
        if jogador == "policial":
            frame = renderizar_tabuleiro(estado, bg, sprites, pos_p_override=casa_temp)
        else:
            frame = renderizar_tabuleiro(estado, bg, sprites, pos_l_override=casa_temp)
        placeholder_img.image(frame, use_container_width=True)
        time.sleep(0.28)
def aplicar_efeito_casa(estado, jogador, dado, placeholder_img, bg, sprites):
    pos = estado[f"{jogador}_pos"]
    nome_jogador = "Kelly" if jogador == "policial" else "Harry"
    if pos in (8, 23, 38):
        estado[f"{jogador}_elevador"] = True
        registrar_log(estado, f"{nome_jogador} entrou no Elevador (Casa {pos})! Na próxima rodada usará o dado de 0 a 4.")
        return
    item = estado["itens"].get(pos)
    if not item:
        return
    if item == "radio":
        if jogador == "policial":
            ant = estado["policial_pos"]
            novo = min(60, ant + dado)
            animar_movimento(estado, "policial", ant, novo, placeholder_img, bg, sprites)
            estado["policial_pos"] = novo
            registrar_log(estado, f"RÁDIO ANTIGO! Kelly pediu reforços e avançou +{dado} casas extras!")
        else:
            registrar_log(estado, "Harry passou pelo Rádio Antigo, mas não sabe operá-lo.")
    elif item == "mala":
        if jogador == "policial":
            ant = estado["ladrao_pos"]
            novo = max(1, ant - dado)
            animar_movimento(estado, "ladrao", ant, novo, placeholder_img, bg, sprites)
            estado["ladrao_pos"] = novo
            del estado["itens"][pos]
            registrar_log(estado, f"MALA ROUBADA! Kelly recuperou pistas e Harry recuou -{dado} casas!")
        else:
            del estado["itens"][pos]
            registrar_log(estado, "Harry escondeu a mala roubada! O item sumiu do mapa.")
    elif item == "dinheiro":
        if jogador == "policial":
            estado["pular_turno"]["ladrao"] = True
            del estado["itens"][pos]
            registrar_log(estado, "SACO DE DINHEIRO! A passagem bloqueou Harry, que perderá a próxima rodada!")
        else:
            ant = estado["ladrao_pos"]
            novo = min(60, ant + 2)
            animar_movimento(estado, "ladrao", ant, novo, placeholder_img, bg, sprites)
            estado["ladrao_pos"] = novo
            del estado["itens"][pos]
            registrar_log(estado, "Harry pegou o Saco de Dinheiro e ganhou +2 casas de impulso!")
    elif item == "biplano":
        if jogador == "policial":
            ant = estado["policial_pos"]
            novo = max(1, ant - dado)
            animar_movimento(estado, "policial", ant, novo, placeholder_img, bg, sprites)
            estado["policial_pos"] = novo
            registrar_log(estado, f"BIPLANO! O avião atingiu Kelly, que recuou -{dado} casas!")
        else:
            ant = estado["ladrao_pos"]
            novo = min(60, ant + 2)
            animar_movimento(estado, "ladrao", ant, novo, placeholder_img, bg, sprites)
            estado["ladrao_pos"] = novo
            registrar_log(estado, "O Biplano deu cobertura aérea para Harry (+2 casas)!")
    elif item == "carrinho":
        if jogador == "policial":
            ant = estado["ladrao_pos"]
            novo = min(60, ant + dado)
            animar_movimento(estado, "ladrao", ant, novo, placeholder_img, bg, sprites)
            estado["ladrao_pos"] = novo
            registrar_log(estado, f"CARRINHO DE COMPRAS! Kelly tropeçou e Harry ganhou +{dado} casas de vantagem!")
        else:
            ant = estado["ladrao_pos"]
            novo = min(60, ant + 4)
            animar_movimento(estado, "ladrao", ant, novo, placeholder_img, bg, sprites)
            estado["ladrao_pos"] = novo
            registrar_log(estado, "Harry subiu no Carrinho de Compras e deslizou +4 casas!")
    elif item == "bola":
        estado["pular_turno"][jogador] = True
        registrar_log(estado, f"BOLA DE PRAIA! {nome_jogador} escorregou e perderá a próxima rodada!")
    elif item == "surpresa":
        del estado["itens"][pos]
        sorte = random.choice((True, False))
        if jogador == "policial":
            if sorte:
                ant = estado["policial_pos"]
                novo = min(60, ant + 4)
                animar_movimento(estado, "policial", ant, novo, placeholder_img, bg, sprites)
                estado["policial_pos"] = novo
                registrar_log(estado, "BLOCO SURPRESA (SORTE)! Helicóptero iluminou o telhado: Kelly +4 casas!")
            else:
                ant = estado["policial_pos"]
                novo = max(1, ant - 3)
                animar_movimento(estado, "policial", ant, novo, placeholder_img, bg, sprites)
                estado["policial_pos"] = novo
                registrar_log(estado, "BLOCO SURPRESA (AZAR)! Fumaça da chaminé: Kelly recuou -3 casas!")
        else:
            if sorte:
                ant = estado["ladrao_pos"]
                novo = min(60, ant + 3)
                animar_movimento(estado, "ladrao", ant, novo, placeholder_img, bg, sprites)
                estado["ladrao_pos"] = novo
                registrar_log(estado, "BLOCO SURPRESA (SORTE)! Corda de fuga: Harry avançou +3 casas!")
            else:
                estado["pular_turno"]["ladrao"] = True
                registrar_log(estado, "BLOCO SURPRESA (AZAR)! O saco rasgou e Harry perderá 1 turno!")
def executar_jogada(estado, jogador, placeholder_img, placeholder_dado, bg, sprites):
    nome_jogador = "Kelly" if jogador == "policial" else "Harry"
    proximo = "ladrao" if jogador == "policial" else "policial"
    if estado[f"{jogador}_elevador"]:
        for _ in range(6):
            placeholder_dado.markdown(f"### 🛗 Sorteando andar: **{random.randint(0, 4)}**")
            time.sleep(0.12)
        dado_elev = random.randint(0, 4)
        placeholder_dado.markdown(f"### 🛗 Elevador parou no: **{dado_elev}**")
        time.sleep(0.4)
        estado[f"{jogador}_elevador"] = False
        destinos = {1: 8, 2: 23, 3: 38, 4: 46}
        if dado_elev == 0:
            registrar_log(estado, f"{nome_jogador} tirou 0 no Elevador! Emperrou e ficou no mesmo lugar.")
        else:
            nova_casa = destinos[dado_elev]
            estado[f"{jogador}_pos"] = nova_casa
            nome_andar = f"{dado_elev}º Andar" if dado_elev <= 3 else "Terraço"
            registrar_log(estado, f"{nome_jogador} tirou {dado_elev} no Elevador e foi direto para o {nome_andar} (Casa {nova_casa})!")
    else:
        faces = ("⚀", "⚁", "⚂", "⚃", "⚄", "⚅")
        for _ in range(7):
            r_temp = random.randint(1, 6)
            placeholder_dado.markdown(f"## 🎲 Rolando dado: {faces[r_temp - 1]} ({r_temp})")
            time.sleep(0.12)
        dado = random.randint(1, 6)
        placeholder_dado.markdown(f"## 🎲 Resultado: {faces[dado - 1]} **{dado}**")
        time.sleep(0.3)
        pos_inicial = estado[f"{jogador}_pos"]
        pos_destino = min(60, pos_inicial + dado)
        animar_movimento(estado, jogador, pos_inicial, pos_destino, placeholder_img, bg, sprites)
        estado[f"{jogador}_pos"] = pos_destino
        registrar_log(estado, f"{nome_jogador} tirou {dado} e foi para a Casa {pos_destino}.")
        if not checar_vitoria(estado):
            aplicar_efeito_casa(estado, jogador, dado, placeholder_img, bg, sprites)
    if checar_vitoria(estado):
        return
    if estado["pular_turno"][proximo]:
        estado["pular_turno"][proximo] = False
        nome_prox = "Kelly" if proximo == "policial" else "Harry"
        registrar_log(estado, f"{nome_prox} perdeu a vez por causa do obstáculo! Jogue novamente.")
    else:
        estado["turno"] = proximo

bg_img, sprites_dict = carregar_assets()

st.sidebar.title("Sala Online")
codigo_sala = st.sidebar.text_input("Código da Sala:", value="SALA1").strip().upper()
papel = st.sidebar.radio(
    "Escolha seu Personagem:",
    ("policial", "ladrao", "ambos"),
    format_func=lambda x: "Keystone Kelly (Policial)" if x == "policial" else ("Harry Hooligan (Ladrão)" if x == "ladrao" else "Modo Teste (Controlar Ambos)")
)

if codigo_sala not in salas:
    criar_ou_resetar_sala(codigo_sala)
estado = salas[codigo_sala]

st.sidebar.divider()
st.sidebar.subheader("Placar da Sala")
col_p1, col_p2 = st.sidebar.columns(2)
col_p1.metric("Kelly", estado["placar"]["policial"])
col_p2.metric("Harry", estado["placar"]["ladrao"])

if st.sidebar.button("Nova Partida (Mesma Sala)", use_container_width=True):
    criar_ou_resetar_sala(codigo_sala, manter_placar=True)
    st.rerun()

st.sidebar.divider()
st.sidebar.subheader("Regras e Poderes")
st.sidebar.caption("Objetivo: Kelly prende Harry se cair na mesma casa ou ultrapassar. Harry vence na Casa 60.")
st.sidebar.caption("Elevador (8, 23, 38): Rola dado de 0 a 4 no turno seguinte (0=trava, 1-3=andares, 4=Terraço).")
st.sidebar.caption("Rádio: Kelly +dado | Mala: Harry -dado | Dinheiro: Harry perde 1 turno.")
st.sidebar.caption("Biplano: Kelly -dado | Carrinho: Harry +dado | Bola: Perde 1 turno | (?): Sorte/Azar.")

st.markdown(f"### Emporium de Southwick — Sala: `{codigo_sala}`")
placeholder_tabuleiro = st.empty()
tabuleiro_atual = renderizar_tabuleiro(estado, bg_img, sprites_dict)
placeholder_tabuleiro.image(tabuleiro_atual, use_container_width=True)

col_ctrl, col_log = st.columns(2)

with col_ctrl:
    st.subheader("Controles da Rodada")
    placeholder_dado = st.empty()
    st.write(f"Posição Atual: Kelly Casa {estado['policial_pos']} | Harry Casa {estado['ladrao_pos']}")
    if estado["vencedor"]:
        if estado["vencedor"] == "policial":
            st.success("FIM DE JOGO! Keystone Kelly prendeu o ladrão!")
        else:
            st.error("FIM DE JOGO! Harry Hooligan escapou pelo terraço!")
    else:
        turno_atual = estado["turno"]
        if papel == "ambos" or turno_atual == papel:
            nome_vez = "Keystone Kelly (Policial)" if turno_atual == "policial" else "Harry Hooligan (Ladrão)"
            st.info(f"VEZ DE JOGAR: {nome_vez}")
            no_elev = estado[f"{turno_atual}_elevador"]
            texto_botao = f"Rolar Dado do Elevador (0 a 4) - {nome_vez}" if no_elev else f"Rolar Dado (1 a 6) - {nome_vez}"
            if st.button(texto_botao, type="primary", use_container_width=True):
                executar_jogada(estado, turno_atual, placeholder_tabuleiro, placeholder_dado, bg_img, sprites_dict)
                st.rerun()
        else:
            oponente = "Harry Hooligan (Ladrão)" if papel == "policial" else "Keystone Kelly (Policial)"
            st.warning(f"Aguardando jogada de {oponente}...")
            time.sleep(2)
            st.rerun()
with col_log:
    st.subheader("Histórico da Perseguição")
    for msg in estado["log"]:
        st.write(msg)
