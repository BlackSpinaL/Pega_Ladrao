import streamlit as st
import streamlit.components.v1 as components
import random, time, base64, json
from io import BytesIO
from PIL import Image

st.set_page_config(page_title="Keystone Kapers: Duelo Online", page_icon="🚔", layout="wide")

@st.cache_resource
def carregar_assets_b64():
    def img_to_b64(img):
        buf = BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()

    bg = Image.open("cenario.png").convert("RGBA")
    bg_b64 = img_to_b64(bg)

    sheet = Image.open("sprites.png").convert("RGBA")
    w, h = sheet.size
    col_w, row_h = w // 3, h // 3
    nomes = ("policial", "ladrao", "radio", "mala", "dinheiro", "biplano", "carrinho", "bola", "surpresa")
    sprites_b64 = {}
    idx = 0
    for r in range(3):
        for c in range(3):
            crop = sheet.crop((c * col_w + int(col_w * 0.25), r * row_h + int(row_h * 0.13), (c + 1) * col_w - 8, (r + 1) * row_h - 8))
            datas = [(255, 255, 255, 0) if (p[0] > 230 and p[1] > 230 and p[2] > 230) else p for p in crop.getdata()]
            crop.putdata(datas)
            sprites_b64[nomes[idx]] = img_to_b64(crop)
            idx += 1
    return bg_b64, sprites_b64

@st.cache_resource
def obter_salas():
    return {}

salas = obter_salas()

def resetar_sala(sala, manter_placar=False):
    placar = salas[sala]["placar"] if (manter_placar and sala in salas) else {"policial": 0, "ladrao": 0}
    salas[sala] = {
        "p_pos": 1, "l_pos": 9,
        "p_pos_ant": 1, "l_pos_ant": 9,
        "turno": "policial",
        "dado_rodada": 0,
        "tipo_dado": "normal",
        "roll_id": 0,
        "decisao_elevador": False,
        "elev": {"policial": False, "ladrao": False},
        "pular": {"policial": False, "ladrao": False},
        "itens": {5: "radio", 12: "bola", 19: "carrinho", 27: "mala", 34: "biplano", 42: "dinheiro", 51: "surpresa", 56: "surpresa"},
        "vencedor": None,
        "placar": placar,
        "ultimo_evento": "Perseguição iniciada! Policial (Casa 1) vs Ladrão (Casa 9)."
    }

def passar_turno(estado, jogador):
    outro = "ladrao" if jogador == "policial" else "policial"
    if estado["p_pos"] >= estado["l_pos"]:
        estado["vencedor"] = "policial"
        estado["placar"]["policial"] += 1
        estado["ultimo_evento"] = "CAPTURADO! Policial prendeu Ladrão Hooligan!"
    elif estado["l_pos"] >= 60:
        estado["l_pos"] = 60
        estado["vencedor"] = "ladrao"
        estado["placar"]["ladrao"] += 1
        estado["ultimo_evento"] = "FUGA! Ladrão Hooligan escapou pelo terraço!"
    elif estado["pular"][outro]:
        estado["pular"][outro] = False
        estado["ultimo_evento"] = f"{'Policial' if outro == 'policial' else 'Ladrão'} perdeu a vez por causa do obstáculo!"
    else:
        estado["turno"] = outro

def finalizar_turno_casa(estado, jogador):
    nome = "Policial" if jogador == "policial" else "Ladrão"
    pos = estado["p_pos" if jogador == "policial" else "l_pos"]
    d = estado["dado_rodada"]

    if estado["p_pos"] < estado["l_pos"] and estado["l_pos"] < 60:
        if pos in (8, 23, 38):
            estado["decisao_elevador"] = True
            estado["ultimo_evento"] = f"{nome} chegou na porta do Elevador (Casa {pos})! Escolha se deseja entrar."
            return
        elif pos in estado["itens"]:
            item = estado["itens"][pos]
            if item == "radio" and jogador == "policial":
                estado["p_pos"] = min(60, estado["p_pos"] + d)
                estado["ultimo_evento"] = f"RÁDIO! Policial ganhou reforço e avançou +{d} casas!"
            elif item == "mala" and jogador == "policial":
                estado["l_pos"] = max(1, estado["l_pos"] - d)
                del estado["itens"][pos]
                estado["ultimo_evento"] = f"MALA! Ladrão recuou -{d} casas!"
            elif item == "dinheiro":
                del estado["itens"][pos]
                if jogador == "policial":
                    estado["pular"]["ladrao"] = True
                    estado["ultimo_evento"] = "DINHEIRO! Ladrão perdeu a próxima rodada!"
                else:
                    estado["l_pos"] = min(60, estado["l_pos"] + 2)
                    estado["ultimo_evento"] = "Ladrão pegou o dinheiro (+2 casas)!"
            elif item == "biplano":
                if jogador == "policial":
                    estado["p_pos"] = max(1, estado["p_pos"] - d)
                    estado["ultimo_evento"] = f"BIPLANO! Policial recuou -{d} casas!"
                else:
                    estado["l_pos"] = min(60, estado["l_pos"] + 2)
                    estado["ultimo_evento"] = "Biplano deu cobertura ao Ladrão (+2 casas)!"
            elif item == "carrinho":
                if jogador == "policial":
                    estado["l_pos"] = min(60, estado["l_pos"] + d)
                    estado["ultimo_evento"] = f"CARRINHO! Policial tropeçou e Ladrão avançou +{d}!"
                else:
                    estado["l_pos"] = min(60, estado["l_pos"] + 4)
                    estado["ultimo_evento"] = "Ladrão deslizou no carrinho (+4 casas)!"
            elif item == "bola":
                estado["pular"][jogador] = True
                estado["ultimo_evento"] = f"BOLA DE PRAIA! {nome} perdeu a próxima rodada!"
            elif item == "surpresa":
                del estado["itens"][pos]
                sorte = random.choice((True, False))
                if jogador == "policial":
                    estado["p_pos"] = min(60, estado["p_pos"] + 4) if sorte else max(1, estado["p_pos"] - 3)
                    estado["ultimo_evento"] = "SORTE! Policial +4 casas!" if sorte else "AZAR! Policial -3 casas!"
                else:
                    if sorte:
                        estado["l_pos"] = min(60, estado["l_pos"] + 3)
                        estado["ultimo_evento"] = "SORTE! Ladrão +3 casas!"
                    else:
                        estado["pular"]["ladrao"] = True
                        estado["ultimo_evento"] = "AZAR! Ladrão perdeu 1 turno!"

    passar_turno(estado, jogador)

def processar_rolagem(estado, jogador):
    nome = "Policial" if jogador == "policial" else "Ladrão"
    estado["p_pos_ant"] = estado["p_pos"]
    estado["l_pos_ant"] = estado["l_pos"]
    estado["roll_id"] += 1

    if estado["elev"][jogador]:
        d = random.randint(0, 4)
        estado["dado_rodada"] = d
        estado["tipo_dado"] = "elevador"
        estado["elev"][jogador] = False
        destinos = {1: 8, 2: 23, 3: 38, 4: 46}
        if d == 0:
            estado["ultimo_evento"] = f"{nome} tirou 0 no Elevador! Emperrou."
        else:
            nova = destinos[d]
            if jogador == "policial":
                estado["p_pos"] = nova
            else:
                estado["l_pos"] = nova
            estado["ultimo_evento"] = f"{nome} tirou {d} no Elevador e foi para a Casa {nova}!"
        passar_turno(estado, jogador)
    else:
        d = random.randint(1, 6)
        estado["dado_rodada"] = d
        estado["tipo_dado"] = "normal"
        if jogador == "policial":
            estado["p_pos"] = min(60, estado["p_pos"] + d)
        else:
            estado["l_pos"] = min(60, estado["l_pos"] + d)
        estado["ultimo_evento"] = f"{nome} tirou {d} no dado!"
        finalizar_turno_casa(estado, jogador)

bg_b64, sprites_b64 = carregar_assets_b64()

st.sidebar.title("Sala Online")
sala = st.sidebar.text_input("Código da Sala:", value="SALA1").strip().upper()
papel = st.sidebar.radio(
    "Seu Personagem:",
    ("ambos", "policial", "ladrao"),
    format_func=lambda x: {"ambos": "Modo Teste (Controlar Ambos)", "policial": "Keystone Policial (Policial)", "ladrao": "Ladrão Hooligan (Ladrão)"}[x]
)

if sala not in salas or "roll_id" not in salas[sala]:
    resetar_sala(sala)
estado = salas[sala]

st.sidebar.divider()
c1, c2 = st.sidebar.columns(2)
c1.metric("Policial", estado["placar"]["policial"])
c2.metric("Ladrão", estado["placar"]["ladrao"])

if st.sidebar.button("Nova Partida", use_container_width=True):
    resetar_sala(sala, manter_placar=True)
    st.rerun()

vez = estado["turno"]
nome_vez = "Policial" if vez == "policial" else "Ladrão"
pode_jogar = (papel == "ambos" or vez == papel) and (estado["vencedor"] is None)

# Painel Superior: Dado Gigante Clicável + Status da Rodada
col_dado, col_info = st.columns([1, 2.5])

with col_dado:
    no_elev = estado["elev"][vez]
    tipo_atual = "elevador" if (pode_jogar and not estado["decisao_elevador"] and no_elev) else estado["tipo_dado"]
    dado_html = f"""
    <div style="display:flex; flex-direction:column; align-items:center; justify-content:center; background:#1e1e2e; padding:14px; border-radius:14px; border:3px solid {'#00ff88' if pode_jogar else '#555'};">
      <div id="dice-box" style="width:88px; height:88px; background:white; border-radius:16px; display:flex; align-items:center; justify-content:center; font-size:48px; font-weight:900; color:#111; box-shadow:0 6px 18px rgba(0,0,0,0.6); user-select:none;">
        {estado['dado_rodada'] if estado['dado_rodada'] > 0 or estado['roll_id'] > 0 else '?'}
      </div>
      <div id="dice-label" style="color:#ffd700; font-size:13px; font-weight:bold; margin-top:8px; text-align:center;">
        {'DADO DO ELEVADOR (0-4)' if tipo_atual == 'elevador' else 'DADO COMUM (1-6)'}
      </div>
    </div>
    <style>
      @keyframes spinDice {{
        0% {{ transform: rotate(0deg) scale(1); }}
        50% {{ transform: rotate(180deg) scale(1.18); background:#ffe066; }}
        100% {{ transform: rotate(360deg) scale(1); }}
      }}
      .rolling {{ animation: spinDice 0.55s ease-out; }}
    </style>
    <script>
      const rollId = {estado['roll_id']};
      const finalVal = {estado['dado_rodada']};
      const maxFace = {'4' if estado['tipo_dado'] == 'elevador' else '6'};
      const minFace = {'0' if estado['tipo_dado'] == 'elevador' else '1'};
      const box = document.getElementById("dice-box");
      if (rollId > 0 && sessionStorage.getItem("lastRoll") != String(rollId)) {{
        sessionStorage.setItem("lastRoll", String(rollId));
        box.classList.add("rolling");
        let ticks = 0;
        const iv = setInterval(() => {{
          box.innerText = Math.floor(Math.random() * (maxFace - minFace + 1)) + minFace;
          ticks++;
          if (ticks > 9) {{
            clearInterval(iv);
            box.innerText = finalVal;
          }}
        }}, 55);
      }}
    </script>
    """
    components.html(dado_html, height=150)

    if pode_jogar and not estado["decisao_elevador"]:
        label_btn = f"CLIQUE AQUI PARA ROLAR O DADO ({nome_vez.upper()})"
        if st.button(label_btn, type="primary", use_container_width=True):
            processar_rolagem(estado, vez)
            st.rerun()

with col_info:
    st.markdown(f"### Emporium de Southwick — Sala: `{sala}`")
    st.info(f"**Último acontecimento:** {estado['ultimo_evento']}")
    st.write(f"**Posições:** Policial na **Casa {estado['p_pos']}** | Ladrão na **Casa {estado['l_pos']}**")

    if estado["vencedor"]:
        if estado["vencedor"] == "policial":
            st.success("FIM DE JOGO! O Policial prendeu o Ladrão!")
        else:
            st.error("FIM DE JOGO! O Ladrão escapou pelo terraço!")
    elif estado["decisao_elevador"]:
        if pode_jogar:
            st.warning(f"{nome_vez}, você parou no Elevador! Deseja entrar para usar o dado de 0 a 4 na próxima rodada?")
            b1, b2 = st.columns(2)
            if b1.button("SIM, Entrar no Elevador", type="primary", use_container_width=True):
                estado["elev"][vez] = True
                estado["decisao_elevador"] = False
                estado["ultimo_evento"] = f"{nome_vez} entrou no Elevador e aguarda o próximo turno!"
                passar_turno(estado, vez)
                st.rerun()
            if b2.button("NÃO, Continuar pelo Corredor", use_container_width=True):
                estado["decisao_elevador"] = False
                estado["ultimo_evento"] = f"{nome_vez} ignorou o Elevador."
                passar_turno(estado, vez)
                st.rerun()
        else:
            st.warning(f"Aguardando {nome_vez} decidir se entra no Elevador...")
    elif not pode_jogar:
        st.warning(f"Vez de **{nome_vez}**. Aguardando a jogada do outro jogador...")

# Renderização do Tabuleiro Visual Interativo
dados_js = json.dumps({
    "bg": bg_b64, "sprites": sprites_b64,
    "p_pos": estado["p_pos"], "l_pos": estado["l_pos"],
    "p_ant": estado["p_pos_ant"], "l_ant": estado["l_pos_ant"],
    "itens": estado["itens"], "roll_id": estado["roll_id"]
})

html_tabuleiro = f"""
<div style="position:relative; width:100%; max-width:1100px; margin:auto;">
  <img id="bg" style="width:100%; border-radius:10px; display:block;" />
  <div id="layer" style="position:absolute; top:0; left:0; width:100%; height:100%; pointer-events:none;"></div>
</div>
<script>
const data = {dados_js};
document.getElementById("bg").src = "data:image/png;base64," + data.bg;
const layer = document.getElementById("layer");

function getCoord(casa) {{
  casa = Math.max(1, Math.min(60, casa));
  const andar = Math.floor((casa - 1) / 15);
  const pos = (casa - 1) % 15;
  const yAndares =;
  const xPct = 8 + (pos / 14) * 82;
  return {{ x: xPct, y: yAndares[andar] }};
}}

for (let c = 1; c <= 60; c++) {{
  const pt = getCoord(c);
  const dot = document.createElement("div");
  const isElev = (c === 8 || c === 23 || c === 38);
  dot.style.cssText = `position:absolute; left:${{pt.x}}%; top:${{pt.y + 3}}%; width:${{isElev ? 12 : 7}}px; height:${{isElev ? 12 : 7}}px; border-radius:50%; background:${{isElev ? '#ffd700' : 'rgba(255,255,255,0.65)'}}; border:1px solid #000; transform:translate(-50%,-50%);`;
  layer.appendChild(dot);
}}

for (const [casa, tipo] of Object.entries(data.itens)) {{
  const pt = getCoord(Number(casa));
  const img = document.createElement("img");
  img.src = "data:image/png;base64," + data.sprites[tipo];
  img.style.cssText = `position:absolute; left:${{pt.x}}%; top:${{pt.y}}%; width:4.2%; transform:translate(-50%,-50%);`;
  layer.appendChild(img);
}}

function addChar(id, b64, casa, offsetX) {{
  const pt = getCoord(casa);
  const img = document.createElement("img");
  img.id = id;
  img.src = "data:image/png;base64," + b64;
  img.style.cssText = `position:absolute; left:calc(${{pt.x}}% + ${{offsetX}}px); top:${{pt.y - 1.5}}%; width:5.8%; transform:translate(-50%,-50%); transition: all 0.55s ease-in-out; z-index:10;`;
  layer.appendChild(img);
  return img;
}}

const lImg = addChar("ladrao", data.sprites.ladrao, data.l_ant, 6);
const pImg = addChar("policial", data.sprites.policial, data.p_ant, -8);

setTimeout(() => {{
  const lDest = getCoord(data.l_pos);
  lImg.style.left = `calc(${{lDest.x}}% + 6px)`;
  lImg.style.top = `${{lDest.y - 1.5}}%`;
  const pDest = getCoord(data.p_pos);
  pImg.style.left = `calc(${{pDest.x}}% - 8px)`;
  pImg.style.top = `${{pDest.y - 1.5}}%`;
}}, 120);
</script>
"""
components.html(html_tabuleiro, height=560)

if not pode_jogar and estado["vencedor"] is None:
    time.sleep(2)
    st.rerun()
