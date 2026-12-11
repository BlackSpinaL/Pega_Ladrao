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
        "p_pos": 1, "p_prev": 1,
        "l_pos": 9, "l_prev": 9,
        "turno": "policial",
        "elev": {"policial": False, "ladrao": False},
        "pular": {"policial": False, "ladrao": False},
        "ultimo_dado": None,
        "quem_jogou": None,
        "itens": {5: "radio", 12: "bola", 19: "carrinho", 27: "mala", 34: "biplano", 42: "dinheiro", 51: "surpresa", 56: "surpresa"},
        "vencedor": None,
        "placar": placar,
        "log": ["Perseguição iniciada! Kelly (Casa 1 - Direita) vs Harry (Casa 9)."]
    }

def jogar_turno(estado, jogador):
    nome = "Kelly" if jogador == "policial" else "Harry"
    outro = "ladrao" if jogador == "policial" else "policial"
    estado["p_prev"], estado["l_prev"] = estado["p_pos"], estado["l_pos"]
    estado["quem_jogou"] = jogador

    if estado["elev"][jogador]:
        d = random.randint(0, 4)
        estado["ultimo_dado"] = f"Elevador: {d}"
        estado["elev"][jogador] = False
        destinos = {1: 8, 2: 23, 3: 38, 4: 46}
        if d == 0:
            estado["log"].insert(0, f"🛗 {nome} tirou 0 no Elevador! Emperrou e ficou parado.")
        else:
            estado["p_pos" if jogador == "policial" else "l_pos"] = destinos[d]
            estado["log"].insert(0, f"🛗 {nome} tirou {d} no Elevador e foi para a Casa {destinos[d]}!")
    else:
        d = random.randint(1, 6)
        estado["ultimo_dado"] = d
        chave = "p_pos" if jogador == "policial" else "l_pos"
        estado[chave] = min(60, estado[chave] + d)
        pos = estado[chave]
        estado["log"].insert(0, f"🎲 {nome} tirou {d} e pulou até a Casa {pos}.")

        if estado["p_pos"] < estado["l_pos"] and estado["l_pos"] < 60:
            if pos in (8, 23, 38):
                estado["elev"][jogador] = True
                estado["log"].insert(0, f"🛗 {nome} parou no Elevador (Casa {pos})!")
            elif pos in estado["itens"]:
                item = estado["itens"][pos]
                if item == "radio" and jogador == "policial":
                    estado["p_pos"] = min(60, estado["p_pos"] + d)
                    estado["log"].insert(0, f"📻 RÁDIO! Kelly avançou +{d} casas extras!")
                elif item == "mala" and jogador == "policial":
                    estado["l_pos"] = max(1, estado["l_pos"] - d)
                    del estado["itens"][pos]
                    estado["log"].insert(0, f"💼 MALA! Harry recuou -{d} casas!")
                elif item == "dinheiro":
                    del estado["itens"][pos]
                    if jogador == "policial":
                        estado["pular"]["ladrao"] = True
                        estado["log"].insert(0, "💰 DINHEIRO! Harry perdeu a próxima rodada!")
                    else:
                        estado["l_pos"] = min(60, estado["l_pos"] + 2)
                        estado["log"].insert(0, "💰 Harry pegou o dinheiro (+2 casas)!")
                elif item == "biplano":
                    if jogador == "policial":
                        estado["p_pos"] = max(1, estado["p_pos"] - d)
                        estado["log"].insert(0, f"✈️ BIPLANO! Kelly recuou -{d} casas!")
                    else:
                        estado["l_pos"] = min(60, estado["l_pos"] + 2)
                        estado["log"].insert(0, "✈️ Biplano deu cobertura a Harry (+2 casas)!")
                elif item == "carrinho":
                    if jogador == "policial":
                        estado["l_pos"] = min(60, estado["l_pos"] + d)
                        estado["log"].insert(0, f"🛒 CARRINHO! Kelly tropeçou e Harry avançou +{d}!")
                    else:
                        estado["l_pos"] = min(60, estado["l_pos"] + 4)
                        estado["log"].insert(0, "🛒 Harry deslizou no carrinho (+4 casas)!")
                elif item == "bola":
                    estado["pular"][jogador] = True
                    estado["log"].insert(0, f"🏐 BOLA DE PRAIA! {nome} perdeu a próxima rodada!")
                elif item == "surpresa":
                    del estado["itens"][pos]
                    sorte = random.choice((True, False))
                    if jogador == "policial":
                        estado["p_pos"] = min(60, estado["p_pos"] + 4) if sorte else max(1, estado["p_pos"] - 3)
                        estado["log"].insert(0, "❓ SORTE! Kelly +4 casas!" if sorte else "❓ AZAR! Kelly -3 casas!")
                    else:
                        if sorte:
                            estado["l_pos"] = min(60, estado["l_pos"] + 3)
                            estado["log"].insert(0, "❓ SORTE! Harry +3 casas!")
                        else:
                            estado["pular"]["ladrao"] = True
                            estado["log"].insert(0, "❓ AZAR! Harry perdeu 1 turno!")

    if estado["p_pos"] >= estado["l_pos"]:
        estado["vencedor"] = "policial"
        estado["placar"]["policial"] += 1
        estado["log"].insert(0, "🚔 CAPTURADO! Kelly prendeu Harry!")
    elif estado["l_pos"] >= 60:
        estado["l_pos"] = 60
        estado["vencedor"] = "ladrao"
        estado["placar"]["ladrao"] += 1
        estado["log"].insert(0, "🏃 FUGA! Harry escapou pelo terraço!")
    elif estado["pular"][outro]:
        estado["pular"][outro] = False
        estado["log"].insert(0, f"⏭️ {'Kelly' if outro == 'policial' else 'Harry'} perdeu a vez!")
    else:
        estado["turno"] = outro
bg_b64, sprites_b64 = carregar_assets_b64()

st.sidebar.title("🕹️ Sala Online")
sala = st.sidebar.text_input("Código da Sala:", value="SALA1").strip().upper()
papel = st.sidebar.radio("Seu Personagem:", ("ambos", "policial", "ladrao"), format_func=lambda x: {"ambos": "Modo Teste (Controlar Ambos)", "policial": "👮 Keystone Kelly (Policial)", "ladrao": "🦹 Harry Hooligan (Ladrão)"}[x])

if sala not in salas:
    resetar_sala(sala)
estado = salas[sala]

st.sidebar.divider()
c1, c2 = st.sidebar.columns(2)
c1.metric("👮 Kelly", estado["placar"]["policial"])
c2.metric("🦹 Harry", estado["placar"]["ladrao"])

if st.sidebar.button("🔄 Nova Partida", use_container_width=True):
    resetar_sala(sala, manter_placar=True)
    st.rerun()

st.sidebar.divider()
st.sidebar.caption("1º e 3º Andar: Direita -> Esquerda | 2º Andar e Terraço: Esquerda -> Direita")
st.sidebar.caption("Elevadores (8, 23, 38): Dado 0-4 | Rádio: +dado | Mala: -dado | Dinheiro: Pula vez | Biplano: -dado | Carrinho: +dado | Bola: Pula vez")

dados_js = json.dumps({
    "bg": bg_b64, "sprites": sprites_b64,
    "p_prev": estado["p_prev"], "p_pos": estado["p_pos"],
    "l_prev": estado["l_prev"], "l_pos": estado["l_pos"],
    "itens": estado["itens"], "dado": estado["ultimo_dado"],
    "quem": estado["quem_jogou"]
})

html_tabuleiro = f"""
<div style="position:relative; width:100%; max-width:1100px; margin:auto; font-family:sans-serif;">
  <img id="bg" style="width:100%; border-radius:10px; display:block;" />
  <div id="layer" style="position:absolute; top:0; left:0; width:100%; height:100%; pointer-events:none;"></div>
  <div id="dice-box" style="display:none; position:absolute; top:12px; right:16px; background:rgba(0,0,0,0.85); color:#ffd700; padding:10px 18px; border-radius:12px; font-size:24px; font-weight:bold; border:2px solid #ffd700; z-index:20;"></div>
</div>
<script>
const data = {dados_js};
document.getElementById("bg").src = "data:image/png;base64," + data.bg;
const layer = document.getElementById("layer");

function getCoord(casa) {{
  casa = Math.max(1, Math.min(60, casa));
  const andar = Math.floor((casa - 1) / 15);
  const pos = (casa - 1) % 15;
  const yList =;
  const y = yList[andar];
  const x = (andar === 0 || andar === 2) ? (89 - (pos / 14) * 80) : (9 + (pos / 14) * 80);
  return {{x, y}};
}}

for (let c = 1; c <= 60; c++) {{
  const pt = getCoord(c);
  const dot = document.createElement("div");
  const elev = (c === 8 || c === 23 || c === 38);
  dot.innerText = c;
  dot.style.cssText = `position:absolute; left:${{pt.x}}%; top:${{pt.y + 4}}%; transform:translate(-50%,-50%); width:22px; height:22px; border-radius:50%; background:${{elev ? '#ffd700' : 'rgba(255,255,255,0.9)'}}; color:#000; font-size:11px; font-weight:bold; display:flex; align-items:center; justify-content:center; border:2px solid #111; box-shadow:0 1px 3px rgba(0,0,0,0.6);`;
  layer.appendChild(dot);
}}

for (const [casa, tipo] of Object.entries(data.itens)) {{
  const pt = getCoord(parseInt(casa));
  const img = document.createElement("img");
  img.src = "data:image/png;base64," + data.sprites[tipo];
  img.style.cssText = `position:absolute; left:${{pt.x}}%; top:${{pt.y - 1}}%; transform:translate(-50%,-50%); width:4.2%; z-index:5;`;
  layer.appendChild(img);
}}

function criarChar(tipo, casa, offset) {{
  const pt = getCoord(casa);
  const img = document.createElement("img");
  img.src = "data:image/png;base64," + data.sprites[tipo];
  img.style.cssText = `position:absolute; left:calc(${{pt.x}}% + ${{offset}}px); top:${{pt.y - 2}}%; transform:translate(-50%,-50%); width:5.8%; z-index:10; transition: all 0.25s cubic-bezier(0.34, 1.56, 0.64, 1);`;
  layer.appendChild(img);
  return img;
}}

const elL = criarChar("ladrao", data.l_prev, 6);
const elP = criarChar("policial", data.p_prev, -6);

function animarPassos(el, de, para, offset) {{
  if (de === para) return;
  const passo = para > de ? 1 : -1;
  let atual = de;
  const timer = setInterval(() => {{
    atual += passo;
    const pt = getCoord(atual);
    el.style.left = `calc(${{pt.x}}% + ${{offset}}px)`;
    el.style.top = `${{pt.y - 5}}%`;
    setTimeout(() => {{ el.style.top = `${{pt.y - 2}}%`; }}, 120);
    if (atual === para) clearInterval(timer);
  }}, 280);
}}

if (data.dado !== null) {{
  const dBox = document.getElementById("dice-box");
  dBox.style.display = "block";
  let ticks = 0;
  const dTimer = setInterval(() => {{
    ticks++;
    dBox.innerText = "🎲 " + (Math.floor(Math.random() * 6) + 1);
    if (ticks >= 7) {{
      clearInterval(dTimer);
      dBox.innerText = "🎲 Tirou: " + data.dado;
      animarPassos(elP, data.p_prev, data.p_pos, -6);
      animarPassos(elL, data.l_prev, data.l_pos, 6);
    }}
  }}, 90);
}}
</script>
"""

components.html(html_tabuleiro, height=520)

col1, col2 = st.columns(2)
with col1:
    st.subheader("🎮 Controles")
    st.write(f"**Posição:** 👮 Kelly: Casa `{estado['p_pos']}` | 🦹 Harry: Casa `{estado['l_pos']}`")
    if estado["vencedor"]:
        st.success("🎉 Kelly prendeu o ladrão!" if estado["vencedor"] == "policial" else "🚨 Harry escapou pelo terraço!")
    else:
        vez = estado["turno"]
        if papel == "ambos" or vez == papel:
            nome_vez = "👮 Kelly" if vez == "policial" else "🦹 Harry"
            txt = f"🛗 Rolar Elevador (0-4) — {nome_vez}" if estado["elev"][vez] else f"🎲 Rolar Dado (1-6) — {nome_vez}"
            if st.button(txt, type="primary", use_container_width=True):
                jogar_turno(estado, vez)
                st.rerun()
        else:
            st.warning("⏳ Aguardando jogada do outro jogador...")
            time.sleep(2)
            st.rerun()

with col2:
    st.subheader("📜 Histórico")
    for linha in estado["log"][:6]:
        st.write(linha)
