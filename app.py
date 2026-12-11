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
        "turno": "policial",
        "passos_restantes": 0,
        "dado_rodada": 0,
        "tipo_dado": "normal",
        "roll_id": 0,
        "decisao_elevador": False,
        "elev": {"policial": False, "ladrao": False},
        "pular": {"policial": False, "ladrao": False},
        "itens": {5: "radio", 12: "bola", 19: "carrinho", 27: "mala", 34: "biplano", 42: "dinheiro", 51: "surpresa", 56: "surpresa"},
        "vencedor": None,
        "placar": placar,
        "ultimo_evento": "🚨 Perseguição iniciada! Policial (Casa 1) vs Ladrão (Casa 9)."
    }

def passar_turno(estado, jogador):
    outro = "ladrao" if jogador == "policial" else "policial"
    if estado["p_pos"] >= estado["l_pos"]:
        estado["vencedor"] = "policial"
        estado["placar"]["policial"] += 1
        estado["ultimo_evento"] = "🚔 CAPTURADO! Policial prendeu Ladrão Hooligan!"
    elif estado["l_pos"] >= 60:
        estado["l_pos"] = 60
        estado["vencedor"] = "ladrao"
        estado["placar"]["ladrao"] += 1
        estado["ultimo_evento"] = "🏃 FUGA! Ladrão Hooligan escapou pelo terraço!"
    elif estado["pular"][outro]:
        estado["pular"][outro] = False
        estado["ultimo_evento"] = f"⏭️ {'Policial' if outro == 'policial' else 'Ladrão'} perdeu a vez por causa do obstáculo!"
    else:
        estado["turno"] = outro

def finalizar_turno_casa(estado, jogador):
    nome = "Policial" if jogador == "policial" else "Ladrão"
    pos = estado["p_pos" if jogador == "policial" else "l_pos"]
    d = estado["dado_rodada"]

    if estado["p_pos"] < estado["l_pos"] and estado["l_pos"] < 60:
        if pos in (8, 23, 38):
            estado["decisao_elevador"] = True
            estado["ultimo_evento"] = f"🛗 {nome} chegou na porta do Elevador (Casa {pos})! Escolha se deseja entrar."
            return
        elif pos in estado["itens"]:
            item = estado["itens"][pos]
            if item == "radio" and jogador == "policial":
                estado["p_pos"] = min(60, estado["p_pos"] + d)
                estado["ultimo_evento"] = f"📻 RÁDIO! Policial ganhou reforço e avançou +{d} casas!"
            elif item == "mala" and jogador == "policial":
                estado["l_pos"] = max(1, estado["l_pos"] - d)
                del estado["itens"][pos]
                estado["ultimo_evento"] = f"💼 MALA! Ladrão recuou -{d} casas!"
            elif item == "dinheiro":
                del estado["itens"][pos]
                if jogador == "policial":
                    estado["pular"]["ladrao"] = True
                    estado["ultimo_evento"] = "💰 DINHEIRO! Ladrão perdeu a próxima rodada!"
                else:
                    estado["l_pos"] = min(60, estado["l_pos"] + 2)
                    estado["ultimo_evento"] = "💰 Ladrão pegou o dinheiro (+2 casas)!"
            elif item == "biplano":
                if jogador == "policial":
                    estado["p_pos"] = max(1, estado["p_pos"] - d)
                    estado["ultimo_evento"] = f"✈️ BIPLANO! Policial recuou -{d} casas!"
                else:
                    estado["l_pos"] = min(60, estado["l_pos"] + 2)
                    estado["ultimo_evento"] = "✈️ Biplano deu cobertura a Ladrão (+2 casas)!"
            elif item == "carrinho":
                if jogador == "policial":
                    estado["l_pos"] = min(60, estado["l_pos"] + d)
                    estado["ultimo_evento"] = f"🛒 CARRINHO! Policial tropeçou e Ladrão avançou +{d}!"
                else:
                    estado["l_pos"] = min(60, estado["l_pos"] + 4)
                    estado["ultimo_evento"] = "🛒 Ladrão deslizou no carrinho (+4 casas)!"
            elif item == "bola":
                estado["pular"][jogador] = True
                estado["ultimo_evento"] = f"🏐 BOLA DE PRAIA! {nome} perdeu a próxima rodada!"
            elif item == "surpresa":
                del estado["itens"][pos]
                sorte = random.choice((True, False))
                if jogador == "policial":
                    estado["p_pos"] = min(60, estado["p_pos"] + 4) if sorte else max(1, estado["p_pos"] - 3)
                    estado["ultimo_evento"] = "❓ SORTE! Policial +4 casas!" if sorte else "❓ AZAR! Policial -3 casas!"
                else:
                    if sorte:
                        estado["l_pos"] = min(60, estado["l_pos"] + 3)
                        estado["ultimo_evento"] = "❓ SORTE! Ladrão +3 casas!"
                    else:
                        estado["pular"]["ladrao"] = True
                        estado["ultimo_evento"] = "❓ AZAR! Ladrão perdeu 1 turno!"

    passar_turno(estado, jogador)
bg_b64, sprites_b64 = carregar_assets_b64()

st.sidebar.title("🕹️ Sala Online")
sala = st.sidebar.text_input("Código da Sala:", value="SALA1").strip().upper()
papel = st.sidebar.radio("Seu Personagem:", ("ambos", "policial", "ladrao"), format_func=lambda x: {"ambos": "Modo Teste (Controlar Ambos)", "policial": "👮 Keystone Policial (Policial)", "ladrao": "🦹 Ladrão Hooligan (Ladrão)"}[x])

if sala not in salas or "roll_id" not in salas[sala]:
    resetar_sala(sala)
estado = salas[sala]

st.sidebar.divider()
c1, c2 = st.sidebar.columns(2)
c1.metric("👮 Policial", estado["placar"]["policial"])
c2.metric("🦹 Ladrão", estado["placar"]["ladrao"])

if st.sidebar.button("🔄 Nova Partida", use_container_width=True):
    resetar_sala(sala, manter_placar=True)
    st.rerun()

vez = estado["turno"]
pode_jogar = (papel == "ambos" or vez == papel) and (estado["vencedor"] is None)

dados_js = json.dumps({
    "bg": bg_b64, "sprites": sprites_b64,
    "p_pos": estado["p_pos"], "l_pos": estado["l_pos"],
    "itens": estado["itens"], "passos": estado["passos_restantes"],
    "vez": vez, "pode_andar": pode_jogar and estado["passos_restantes"] > 0
})

html_tabuleiro = f"""
<div id="game-wrap" tabindex="0" style="position:relative; width:100%; max-width:1100px; margin:auto; font-family:sans-serif; outline:none;">
  <img id="bg" style="width:100%; border-radius:10px; display:block;" />
  <div id="layer" style="position:absolute; top:0; left:0; width:100%; height:100%; pointer-events:none;"></div>
  <div id="hud-msg" style="display:none; position:absolute; top:12px; left:50%; transform:translateX(-50%); background:rgba(0,0,0,0.88); color:#ffd700; padding:10px 22px; border-radius:12px; font-size:18px; font-weight:bold; border:2px solid #ffd700; z-index:30; text-align:center;"></div>
</div>
<script>
const data = {dados_js};
document.getElementById("bg").src = "data:image/png;base64," + data.bg;
const layer = document.getElementById("layer");
const wrap = document.getElementById("game-wrap");
const hud = document.getElementById("hud-msg");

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
  img.style.cssText = `position:absolute; left:calc(${{pt.x}}% + ${{offset}}px); top:${{pt.y - 2}}%; transform:translate(-50%,-50%) scaleX(${{pt.dir}}); width:5.8%; z-index:10; transition: left 0.2s ease, top 0.16s cubic-bezier(0.2, 1.8, 0.4, 1);`;
  layer.appendChild(img);
  return img;
}}

const elL = criarChar("ladrao", data.l_pos, 6);
const elP = criarChar("policial", data.p_pos, -6);

let passosRest = data.passos;
let casaAtual = data.vez === "policial" ? data.p_pos : data.l_pos;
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
  hud.innerText = "Passando a vez...";
  setTimeout(() => {{
    const btns = window.parent.document.querySelectorAll("button");
    for (const b of btns) {{
      if (b.textContent && b.textContent.indexOf("SYNC_PASSOS") !== -1) {{
        b.click();
        break;
      }}
    }}
  }}, 350);
}}

function darUmPasso(tecla) {{
  if (!data.pode_andar || passosRest <= 0) return;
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

components.html(html_tabuleiro, height=520)
col1, col2 = st.columns((1, 1.3))
with col1:
    st.subheader("🎮 Controles da Partida")
    st.info(estado["ultimo_evento"])
    st.write(f"**Posição:** 👮 Policial: Casa `{estado['p_pos']}` | 🦹 Ladrão: Casa `{estado['l_pos']}`")

    nome_vez = "👮 Policial" if vez == "policial" else "🦹 Ladrão"
    pode_clicar_dado = pode_jogar and (not estado["decisao_elevador"]) and (estado["passos_restantes"] == 0)
    no_elev = estado["elev"][vez]
    tipo_dado_vis = "elevador" if (pode_clicar_dado and no_elev) else estado["tipo_dado"]

    # Dado Visual 3D Clicável (clicar no dado aciona o botão de rolar)
    dado_html = f"""
    <div id="dice-card" style="display:flex; flex-direction:column; align-items:center; justify-content:center; background:#181825; padding:16px; border-radius:16px; border:3px solid {'#00ff88' if pode_clicar_dado else '#444'}; cursor:{'pointer' if pode_clicar_dado else 'default'}; box-shadow:{'0 0 18px rgba(0,255,136,0.35)' if pode_clicar_dado else 'none'};">
      <div id="dice-box" style="width:92px; height:92px; background:linear-gradient(145deg, #ffffff, #e6e6e6); border-radius:18px; display:flex; align-items:center; justify-content:center; font-size:52px; font-weight:900; color:#111; box-shadow:0 8px 20px rgba(0,0,0,0.6); user-select:none;">
        {estado['dado_rodada'] if estado['roll_id'] > 0 else '🎲'}
      </div>
      <div style="color:{'#00ff88' if pode_clicar_dado else '#ffd700'}; font-size:14px; font-weight:bold; margin-top:10px; text-align:center;">
        {'👆 CLIQUE NO DADO PARA ROLAR (' + ('0-4' if no_elev else '1-6') + ')!' if pode_clicar_dado else ('DADO DO ELEVADOR (0-4)' if tipo_dado_vis == 'elevador' else 'NÚMERO SORTEADO')}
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
      const finalVal = {estado['dado_rodada']};
      const maxFace = {'4' if estado['tipo_dado'] == 'elevador' else '6'};
      const minFace = {'0' if estado['tipo_dado'] == 'elevador' else '1'};
      const canClick = {'true' if pode_clicar_dado else 'false'};
      const box = document.getElementById("dice-box");
      const card = document.getElementById("dice-card");

      if (canClick) {{
        card.classList.add("ready");
        card.onclick = () => {{
          const btns = window.parent.document.querySelectorAll("button");
          for (const b of btns) {{
            if (b.textContent && b.textContent.indexOf("Rolar ") !== -1) {{
              b.click();
              break;
            }}
          }}
        }};
      }}

      if (rollId > 0 && sessionStorage.getItem("lastRoll") != String(rollId)) {{
        sessionStorage.setItem("lastRoll", String(rollId));
        box.classList.add("rolling");
        let ticks = 0;
        const iv = setInterval(() => {{
          box.innerText = Math.floor(Math.random() * (maxFace - minFace + 1)) + minFace;
          ticks++;
          if (ticks > 10) {{
            clearInterval(iv);
            box.innerText = finalVal;
          }}
        }}, 55);
      }}
    </script>
    """
    components.html(dado_html, height=165)

    if estado["vencedor"]:
        st.success("🎉 Policial prendeu o ladrão!" if estado["vencedor"] == "policial" else "🚨 Ladrão escapou pelo terraço!")
    elif pode_jogar:
        if estado["decisao_elevador"]:
            st.warning(f"🛗 **{nome_vez}** está na porta do Elevador! O que deseja fazer?")
            ce1, ce2 = st.columns(2)
            if ce1.button("🛗 Entrar no Elevador (Rolar 0-4)", type="primary", use_container_width=True):
                estado["decisao_elevador"] = False
                estado["elev"][vez] = True
                estado["ultimo_evento"] = f"🛗 {nome_vez} entrou no Elevador! Rolará 0-4 no próximo turno."
                passar_turno(estado, vez)
                st.rerun()
            if ce2.button("🏃 Continuar a Pé (Ignorar)", use_container_width=True):
                estado["decisao_elevador"] = False
                estado["ultimo_evento"] = f"🏃 {nome_vez} decidiu não usar o elevador."
                passar_turno(estado, vez)
                st.rerun()
        elif estado["passos_restantes"] == 0:
            txt = f"🛗 Rolar Elevador (0-4) — {nome_vez}" if estado["elev"][vez] else f"🎲 Rolar Dado (1-6) — {nome_vez}"
            if st.button(txt, type="primary", use_container_width=True):
                estado["roll_id"] += 1
                if estado["elev"][vez]:
                    d = random.randint(0, 4)
                    estado["dado_rodada"] = d
                    estado["tipo_dado"] = "elevador"
                    estado["elev"][vez] = False
                    destinos = {1: 8, 2: 23, 3: 38, 4: 46}
                    pos_atual = estado["p_pos" if vez == "policial" else "l_pos"]
                    if d == 0:
                        estado["ultimo_evento"] = f"🛗 {nome_vez} tirou 0 no Elevador! Emperrou e ficou na Casa {pos_atual}."
                    elif destinos[d] == pos_atual:
                        estado["ultimo_evento"] = f"🛗 {nome_vez} tirou {d} e o elevador permaneceu no mesmo andar (Casa {pos_atual})."
                    else:
                        estado["p_pos" if vez == "policial" else "l_pos"] = destinos[d]
                        nome_andar = f"{d}º Andar" if d <= 3 else "Terraço"
                        estado["ultimo_evento"] = f"🛗 {nome_vez} tirou {d} no Elevador e foi para o {nome_andar} (Casa {destinos[d]})!"
                    passar_turno(estado, vez)
                else:
                    d = random.randint(1, 6)
                    estado["dado_rodada"] = d
                    estado["tipo_dado"] = "normal"
                    estado["passos_restantes"] = d
                    estado["ultimo_evento"] = f"🎲 {nome_vez} tirou {d}! Use as setas direcionais para andar."
                st.rerun()
        else:
            st.info(f"⌨️ Clique na imagem acima e use as **setas do teclado** (⬅️ ➡️ ⬆️) para dar **{estado['passos_restantes']}** passos!")
            if st.button("🦘 Dar 1 Pulo (Celular/Mouse)", use_container_width=True):
                chave = "p_pos" if vez == "policial" else "l_pos"
                estado[chave] = min(60, estado[chave] + 1)
                estado["passos_restantes"] -= 1
                if estado["passos_restantes"] == 0 or estado[chave] >= 60 or (vez == "policial" and estado["p_pos"] >= estado["l_pos"]):
                    estado["passos_restantes"] = 0
                    finalizar_turno_casa(estado, vez)
                st.rerun()
            if st.button("SYNC_PASSOS"):
                chave = "p_pos" if vez == "policial" else "l_pos"
                estado[chave] = min(60, estado[chave] + estado["passos_restantes"])
                estado["passos_restantes"] = 0
                finalizar_turno_casa(estado, vez)
                st.rerun()
    else:
        st.warning("⏳ Aguardando jogada do outro jogador...")
        time.sleep(2)
        st.rerun()

with col2:
    st.subheader("📖 Regras & Poderes dos Objetos")
    st.write("• **Objetivo:** 👮 Policial prende Ladrão se cair na mesma casa ou ultrapassar. 🦹 Ladrão vence ao chegar na Casa 60.")
    st.write("• **Movimentação:** 1º e 3º andar vão da Direita → Esquerda; 2º andar e Terraço vão da Esquerda → Direita.")
    st.write("• **🛗 Elevador (Casas 8, 23, 38):** Você escolhe se entra. No turno seguinte, rola dado de 0 a 4 (0=trava, 1-3=andares, 4=Terraço).")
    st.write("• **📻 Rádio Antigo (Casa 5):** Policial aciona reforços e avança +dado extra.")
    st.write("• **🏐 Bola de Praia (Casa 12):** Quem cair escorrega e perde 1 rodada.")
    st.write("• **🛒 Carrinho (Casa 19):** Se Policial cair, Ladrão ganha +dado; se Ladrão cair, desliza +4 casas.")
    st.write("• **💼 Mala Roubada (Casa 27):** Se Policial pegar, Ladrão recua -dado; se Ladrão pegar, o item some.")
    st.write("• **✈️ Biplano (Casa 34):** Se Policial cair, recua -dado; se Ladrão cair, avança +2 casas.")
    st.write("• **💰 Saco de Dinheiro (Casa 42):** Se Policial pegar, Ladrão perde 1 rodada; se Ladrão pegar, avança +2 casas.")
    st.write("• **❓ Bloco Surpresa (Casas 51, 56):** Sorte ou azar aleatório na reta final do Terraço!")
