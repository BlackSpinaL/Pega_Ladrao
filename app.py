import streamlit as st
import random
import time
from PIL import Image, ImageDraw

# Configuração da página
st.set_page_config(page_title="Keystone Kapers: Duelo Online", page_icon="🚔", layout="wide")

# ==========================================
# 1. PROCESSAMENTO AUTOMÁTICO DOS SPRITES
# ==========================================
@st.cache_resource
def carregar_assets():
    bg = Image.open("cenario.png").convert("RGBA")
    sheet = Image.open("sprites.png").convert("RGBA")
    
    w, h = sheet.size
    col_w = w // 3
    row_h = h // 3
    
    nomes = [
        "policial", "ladrao", "radio",
        "mala", "dinheiro", "biplano",
        "carrinho", "bola", "surpresa"
    ]
    
    sprites = {}
    idx = 0
    for r in range(3):
        for c in range(3):
            left = c * col_w + int(col_w * 0.18)
            top = r * row_h + int(row_h * 0.08)
            right = (c + 1) * col_w - int(col_w * 0.05)
            bottom = (r + 1) * row_h - int(row_h * 0.05)
            
            crop = sheet.crop((left, top, right, bottom))
            
            datas = crop.getdata()
            new_data = []
            for item in datas:
                if item[0] > 235 and item[1] > 235 and item[2] > 235:
                    new_data.append((255, 255, 255, 0))
                else:
                    new_data.append(item)
            crop.putdata(new_data)
            
            tamanho = (68, 68) if nomes[idx] in ["policial", "ladrao"] else (48, 48)
            sprites[nomes[idx]] = crop.resize(tamanho, Image.Resampling.LANCZOS)
            idx += 1
            
    return bg, sprites

# ==========================================
# 2. MAPEAMENTO DAS 60 CASAS NO CENÁRIO
# ==========================================
def obter_coordenadas(casa, w, h):
    """Converte a casa (1 a 60) em coordenadas (X, Y) proporcionais à imagem."""
    casa = max(1, min(60, casa))
    andar = (casa - 1) // 15
    pos_no_andar = (casa - 1) % 15
    
    y_andares = [0.78, 0.56, 0.34, 0.14]
    y = int(h * y_andares[andar])
    
    x_pct = 0.08 + (pos_no_andar / 14.0) * 0.82
    x = int(w * x_pct)
    return x, y

# ==========================================
# 3. ESTADO COMPARTILHADO DAS SALAS ONLINE
# ==========================================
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
        "log": ["🚨 A perseguição começou no Emporium de Southwick! Kelly (Casa 1) vs Harry (Casa 9)."]
    }

# ==========================================
# 4. LÓGICA DO JOGO E PODERES DOS OBJETOS
# ==========================================
def registrar_log(estado, texto):
    estado["log"].insert(0, texto)
    if len(estado["log"]) > 8:
        estado["log"].pop()

def checar_vitoria(estado):
    if estado["policial_pos"] >= estado["ladrao_pos"]:
        estado["vencedor"] = "policial"
        estado["placar"]["policial"] += 1
        registrar_log(estado, "🚔 CAPTURADO! Keystone Kelly prendeu Harry Hooligan!")
        return True
    if estado["ladrao_pos"] >= 60:
        estado["ladrao_pos"] = 60
        estado["vencedor"] = "ladrao"
        estado["placar"]["ladrao"] += 1
        registrar_log(estado, "🏃 FUGA! Harry Hooligan escapou pelo terraço!")
        return True
    return False

def aplicar_efeito_casa(estado, jogador, dado):
    pos = estado[f"{jogador}_pos"]
    nome_jogador = "👮 Kelly" if jogador == "policial" else "🦹 Harry"
    
    # 1. Checa se caiu no Elevador (Casas 8, 23, 38)
    if pos in:
        estado[f"{jogador}_elevador"] = True
        registrar_log(estado, f"🛗 {nome_jogador} entrou no Elevador (Casa {pos})! Na próxima rodada usará o dado de 0 a 4.")
        return

    # 2. Checa se há algum item na casa
    item = estado["itens"].get(pos)
    if not item:
        return

    if item == "radio":
        if jogador == "policial":
            estado["policial_pos"] += dado
            registrar_log(estado, f"📻 RÁDIO ANTIGO! Kelly pediu reforços e avançou +{dado} casas extras!")
        else:
            registrar_log(estado, "📻 Harry passou pelo Rádio Antigo, mas não sabe operá-lo.")

    elif item == "mala":
        if jogador == "policial":
            estado["ladrao_pos"] = max(1, estado["ladrao_pos"] - dado)
            del estado["itens"][pos]
            registrar_log(estado, f"💼 MALA ROUBADA! Kelly recuperou pistas e Harry recuou -{dado} casas!")
        else:
            del estado["itens"][pos]
            registrar_log(estado, "💼 Harry escondeu a mala roubada! O item sumiu do mapa.")

    elif item == "dinheiro":
        if jogador == "policial":
            estado["pular_turno"]["ladrao"] = True
            del estado["itens"][pos]
            registrar_log(estado, "💰 SACO DE DINHEIRO! A passagem bloqueou Harry, que perderá a próxima rodada!")
        else:
            estado["ladrao_pos"] += 2
            del estado["itens"][pos]
            registrar_log(estado, "💰 Harry pegou o Saco de Dinheiro e ganhou +2 casas de impulso!")

    elif item == "biplano":
        if jogador == "policial":
            estado["policial_pos"] = max(1, estado["policial_pos"] - dado)
            registrar_log(estado, f"✈️ BIPLANO! O avião atingiu Kelly, que recuou -{dado} casas!")
        else:
            estado["ladrao_pos"] += 2
            registrar_log(estado, "✈️ O Biplano deu cobertura aérea para Harry (+2 casas)!")

    elif item == "carrinho":
        if jogador == "policial":
            estado["ladrao_pos"] += dado
            registrar_log(estado, f"🛒 CARRINHO DE COMPRAS! Kelly tropeçou e Harry ganhou +{dado} casas de vantagem!")
        else:
            estado["ladrao_pos"] += 4
            registrar_log(estado, "🛒 Harry subiu no Carrinho de Compras e deslizou +4 casas!")

    elif item == "bola":
        estado["pular_turno"][jogador] = True
        registrar_log(estado, f"🏐 BOLA DE PRAIA! {nome_jogador} escorregou e perderá a próxima rodada!")

    elif item == "surpresa":
        del estado["itens"][pos]
        sorte = random.choice([True, False])
        if jogador == "policial":
            if sorte:
                estado["policial_pos"] += 4
                registrar_log(estado, "❓ BLOCO SURPRESA (SORTE)! Helicóptero iluminou o telhado: Kelly +4 casas!")
            else:
                estado["policial_pos"] = max(1, estado["policial_pos"] - 3)
                registrar_log(estado, "❓ BLOCO SURPRESA (AZAR)! Fumaça da chaminé: Kelly recuou -3 casas!")
        else:
            if sorte:
                estado["ladrao_pos"] += 3
                registrar_log(estado, "❓ BLOCO SURPRESA (SORTE)! Corda de fuga: Harry avançou +3 casas!")
            else:
                estado["pular_turno"]["ladrao"] = True
                registrar_log(estado, "❓ BLOCO SURPRESA (AZAR)! O saco rasgou e Harry perderá 1 turno!")

def executar_jogada(estado, jogador):
    nome_jogador = "👮 Kelly" if jogador == "policial" else "🦹 Harry"
    proximo = "ladrao" if jogador == "policial" else "policial"

    if estado[f"{jogador}_elevador"]:
        dado_elev = random.randint(0, 4)
        estado[f"{jogador}_elevador"] = False
        destinos = {1: 8, 2: 23, 3: 38, 4: 46}
        if dado_elev == 0:
            registrar_log(estado, f"🛗 {nome_jogador} tirou 0 no Elevador! Emperrou e ficou no mesmo lugar.")
        else:
            nova_casa = destinos[dado_elev]
            estado[f"{jogador}_pos"] = nova_casa
            nome_andar = f"{dado_elev}º Andar" if dado_elev <= 3 else "Terraço"
            registrar_log(estado, f"🛗 {nome_jogador} tirou {dado_elev} no Elevador e foi direto para o {nome_andar} (Casa {nova_casa})!")
    else:
        dado = random.randint(1, 6)
        estado[f"{jogador}_pos"] += dado
        registrar_log(estado, f"🎲 {nome_jogador} tirou {dado} e foi para a Casa {min(60, estado[f'{jogador}_pos'])}.")
        if not checar_vitoria(estado):
            aplicar_efeito_casa(estado, jogador, dado)

    if checar_vitoria(estado):
        return

    if estado["pular_turno"][proximo]:
        estado["pular_turno"][proximo] = False
        nome_prox = "👮 Kelly" if proximo == "policial" else "🦹 Harry"
        registrar_log(estado, f"⏭️ {nome_prox} perdeu a vez por causa do obstáculo! Jogue novamente.")
    else:
        estado["turno"] = proximo

# ==========================================
# 5. RENDERIZAÇÃO DO TABULEIRO VISUAL
# ==========================================
def renderizar_tabuleiro(estado, bg, sprites):
    img = bg.copy()
    w, h = img.size
    draw = ImageDraw.Draw(img)

    # Desenha marcações sutis das 60 casas no chão
    for c in range(1, 61):
        cx, cy = obter_coordenadas(c, w, h)
        cor = (255, 215, 0, 220) if c in [8, 23, 38] else (255, 255, 255, 130)
        raio = 7 if c in [8, 23, 38] else 4
        draw.ellipse((cx - raio, cy + 22 - raio, cx + raio, cy + 22 + raio), fill=cor, outline=(0, 0, 0, 180))

    # Desenha os itens ativos no mapa
    for casa, tipo in estado["itens"].items():
        ix, iy = obter_coordenadas(casa, w, h)
        sp = sprites[tipo]
        img.paste(sp, (ix - sp.width // 2, iy - sp.height // 2), sp)

    # Desenha Ladrão e Policial
    lx, ly = obter_coordenadas(estado["ladrao_pos"], w, h)
    sp_l = sprites["ladrao"]
