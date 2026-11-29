import streamlit as st
import sqlite3
from datetime import datetime, timedelta
import pandas as pd
import urllib.parse
import bcrypt
import os
import hmac
import tempfile
from pathlib import Path

# CONFIGURAÇÕES DE PLANOS
PLANOS = {
    "Diária - R$ 7,00":    {"valor": 7.0,  "dias": 1},
    "Semanal - R$ 20,00":  {"valor": 20.0, "dias": 7},
    "Mensal - R$ 65,00":   {"valor": 65.0, "dias": 30},
}


def gerar_link_whatsapp(telefone, mensagem):
    telefone = ''.join(filter(str.isdigit, str(telefone)))
    mensagem_codificada = urllib.parse.quote(mensagem)
    return f"https://wa.me/{telefone}?text={mensagem_codificada}"


def calcular_idade(data_texto):
    """Calcula a idade completa a partir de uma data no formato DD/MM/AAAA."""
    if not data_texto or not str(data_texto).strip():
        return None, "Informe a data de nascimento"
    try:
        nascimento = datetime.strptime(str(data_texto).strip(), "%d/%m/%Y").date()
    except ValueError:
        return None, "Data inválida — use DD/MM/AAAA"

    hoje = datetime.now().date()
    if nascimento > hoje:
        return None, "A data não pode estar no futuro"

    idade = hoje.year - nascimento.year - (
        (hoje.month, hoje.day) < (nascimento.month, nascimento.day)
    )
    return idade, f"{idade} anos"


# CONFIGURAÇÃO DA PÁGINA

st.set_page_config(
    page_title="Sistema de Academia",
    page_icon="🏋️",
    layout="wide"
)

# ESTILO CUSTOMIZADO (CSS)
st.markdown("""
<style>
/* Fundo geral */
.main {
    background-color: #0d0d0d;
}

/* Sidebar */
[data-testid="stSidebar"] {
    background-color: #111111;
    border-right: 2px solid #FF6B00;
}

/* Texto geral */
html, body, [class*="css"] {
    color: #f0f0f0;
}

/* Botões */
.stButton>button {
    background: linear-gradient(90deg, #FF6B00, #FF8C00);
    color: white;
    border-radius: 10px;
    height: 3em;
    width: 100%;
    border: none;
    font-weight: bold;
    transition: 0.3s;
}
.stButton>button:hover {
    background: linear-gradient(90deg, #FF8C00, #FFA500);
    transform: scale(1.02);
}

/* Inputs */
.stTextInput>div>div>input {
    border-radius: 8px;
    background-color: #1a1a1a;
    color: #f0f0f0;
    border: 1px solid #333333;
}
.stTextInput>div>div>input:focus {
    border: 1px solid #FF6B00;
}

/* Tabs */
.stTabs [data-baseweb="tab"] {
    color: #FF6B00;
}
.stTabs [aria-selected="true"] {
    border-bottom: 2px solid #FF6B00;
}

/* Métricas */
[data-testid="metric-container"] {
    background-color: #1a1a1a;
    border: 1px solid #FF6B00;
    border-radius: 10px;
    padding: 15px;
}

/* Dataframe */
[data-testid="stDataFrame"] {
    border: 1px solid #FF6B00;
    border-radius: 10px;
}

/* Divisor */
hr {
    border-color: #FF6B00;
}
</style>
""", unsafe_allow_html=True)

# BANCO


def get_connection():
    """
    Cria uma conexão exclusiva para cada execução/sessão do Streamlit.
    WAL permite leituras simultâneas e timeout aguarda brevemente
    quando outra sessão está gravando no banco.
    """
    conexao = sqlite3.connect(
        "academia.db",
        timeout=30,
        check_same_thread=True
    )
    conexao.execute("PRAGMA busy_timeout = 30000")
    conexao.execute("PRAGMA foreign_keys = ON")
    conexao.execute("PRAGMA journal_mode = WAL")
    return conexao


conn = get_connection()
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS alunos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT,
    telefone TEXT,
    data_inscricao TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS pagamentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    aluno_id INTEGER,
    data_pagamento TEXT,
    proximo_vencimento TEXT,
    valor REAL,
    FOREIGN KEY (aluno_id) REFERENCES alunos(id)
)
""")

conn.commit()

# Adiciona coluna plano se ainda não existir
try:
    cursor.execute(
        "ALTER TABLE pagamentos ADD COLUMN plano TEXT DEFAULT 'Mensal - R$ 65,00'")
    conn.commit()
except sqlite3.OperationalError:
    # A coluna já existe. Qualquer outro erro continua aparecendo.
    pass

try:
    cursor.execute(
        "ALTER TABLE pagamentos ADD COLUMN forma_pagamento TEXT DEFAULT 'Dinheiro'")
    conn.commit()
except sqlite3.OperationalError:
    # A coluna já existe. Qualquer outro erro continua aparecendo.
    pass

# Adiciona colunas novas na tabela alunos
for coluna, tipo in [
    ("data_nascimento", "TEXT"),
    ("genero", "TEXT"),
    ("peso", "TEXT"),
    ("objetivo", "TEXT"),
    ("historico_medico", "INTEGER DEFAULT 0"),
    ("historico_medico_obs", "TEXT"),
    ("medicamentos", "INTEGER DEFAULT 0"),
    ("medicamentos_obs", "TEXT"),
    ("condicionamento", "TEXT"),
    ("condicionamento_obs", "TEXT"),
]:
    try:
        cursor.execute(f"ALTER TABLE alunos ADD COLUMN {coluna} {tipo}")
        conn.commit()
    except sqlite3.OperationalError:
        # A coluna já existe. Qualquer outro erro continua aparecendo.
        pass

# Registra se houve confirmação de que o aluno recebeu o aviso e
# autorizou especificamente o tratamento dos dados sensíveis de saúde.
for coluna, tipo in [
    ("consentimento_saude", "INTEGER NOT NULL DEFAULT 0"),
    ("data_consentimento_saude", "TEXT"),
    ("versao_aviso_privacidade", "TEXT"),
]:
    try:
        cursor.execute(f"ALTER TABLE alunos ADD COLUMN {coluna} {tipo}")
        conn.commit()
    except sqlite3.OperationalError:
        # A coluna já existe. Não altera nem apaga registros antigos.
        pass

# Tabela de medidas corporais
cursor.execute("""
CREATE TABLE IF NOT EXISTS medidas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    aluno_id INTEGER,
    data_medicao TEXT,
    ombro REAL,
    biceps REAL,
    peito REAL,
    cintura REAL,
    quadriceps REAL,
    gluteo REAL,
    panturrilha REAL,
    FOREIGN KEY (aluno_id) REFERENCES alunos(id)
)
""")
conn.commit()

# BANCO LOGIN

cursor.execute("""
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE,
    senha TEXT
)
""")
conn.commit()

# Controle persistente de tentativas de login.
# Após 5 erros, o login fica bloqueado por 5 minutos.
cursor.execute("""
CREATE TABLE IF NOT EXISTS controle_login (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    tentativas INTEGER NOT NULL DEFAULT 0,
    bloqueado_ate TEXT
)
""")
cursor.execute(
    "INSERT OR IGNORE INTO controle_login (id, tentativas, bloqueado_ate) VALUES (1, 0, NULL)"
)
conn.commit()

# Controle separado e persistente para tentativas de recuperação de senha.
cursor.execute("""
CREATE TABLE IF NOT EXISTS controle_recuperacao (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    tentativas INTEGER NOT NULL DEFAULT 0,
    bloqueado_ate TEXT
)
""")
cursor.execute(
    "INSERT OR IGNORE INTO controle_recuperacao (id, tentativas, bloqueado_ate) VALUES (1, 0, NULL)"
)
conn.commit()

def obter_chave_recuperacao():
    """Lê a chave de recuperação de um segredo local, nunca do banco ou do código."""
    chave = os.getenv("ADMIN_RECOVERY_KEY")
    if chave:
        return chave
    try:
        return st.secrets.get("ADMIN_RECOVERY_KEY")
    except Exception:
        return None

# ROTINAS DE BACKUP E RESTAURAÇÃO
PASTA_BACKUPS = Path("backups")
DIAS_RETENCAO_BACKUP = 30

def criar_backup(caminho_destino):
    """Cria uma cópia consistente do banco usando a API nativa do SQLite."""
    caminho_destino = Path(caminho_destino)
    caminho_destino.parent.mkdir(parents=True, exist_ok=True)
    backup_conn = sqlite3.connect(str(caminho_destino), timeout=30)
    try:
        conn.backup(backup_conn)
    finally:
        backup_conn.close()
    return caminho_destino

def fazer_backup_automatico_diario():
    """Gera no máximo um backup automático por dia e mantém os 30 mais recentes."""
    PASTA_BACKUPS.mkdir(parents=True, exist_ok=True)
    hoje = datetime.now().strftime("%Y%m%d")
    caminho = PASTA_BACKUPS / f"academia_auto_{hoje}.db"
    if not caminho.exists():
        criar_backup(caminho)

    backups = sorted(
        PASTA_BACKUPS.glob("academia_auto_*.db"),
        key=lambda arquivo: arquivo.stat().st_mtime,
        reverse=True
    )
    for antigo in backups[DIAS_RETENCAO_BACKUP:]:
        try:
            antigo.unlink()
        except OSError:
            pass

def validar_arquivo_backup(caminho):
    """Confere integridade SQLite e presença das tabelas essenciais."""
    teste = sqlite3.connect(str(caminho))
    try:
        resultado = teste.execute("PRAGMA integrity_check").fetchone()
        if not resultado or resultado[0] != "ok":
            return False, "O arquivo de backup apresenta problemas de integridade."
        tabelas = {
            linha[0] for linha in teste.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        essenciais = {"alunos", "pagamentos", "usuarios", "medidas"}
        faltantes = essenciais - tabelas
        if faltantes:
            return False, "O arquivo não contém todas as tabelas essenciais."
        return True, "Backup válido."
    finally:
        teste.close()

cursor.execute(
    "SELECT id FROM usuarios WHERE username = ?",
    ("admin",)
)
admin_existe = cursor.fetchone()

# Só cria o administrador quando ele ainda não existe.
# A senha inicial fica fora do código, em uma variável de ambiente.
if admin_existe is None:
    senha_inicial = os.getenv("ADMIN_INITIAL_PASSWORD")

    if not senha_inicial:
        st.error(
            "Administrador ainda não configurado. "
            "Defina a variável ADMIN_INITIAL_PASSWORD antes de iniciar o sistema."
        )
        st.stop()

    if len(senha_inicial) < 12:
        st.error("A senha inicial precisa ter pelo menos 12 caracteres.")
        st.stop()

    senha_hash = bcrypt.hashpw(
        senha_inicial.encode("utf-8"),
        bcrypt.gensalt()
    )

    cursor.execute(
        "INSERT INTO usuarios (username, senha) VALUES (?, ?)",
        ("admin", senha_hash)
    )
    conn.commit()

# Backup automático diário após garantir que o banco e o administrador existem.
try:
    fazer_backup_automatico_diario()
except (sqlite3.Error, OSError) as erro_backup:
    st.warning(f"Não foi possível criar o backup automático: {erro_backup}")

# TÍTULO

st.sidebar.markdown(
    "<h2 style='text-align: center; color: #FF6B00; font-weight: bold; padding: 20px 0;'>⚡ ENERGYM FIT</h2>",
    unsafe_allow_html=True
)

# TELA DE LOGIN

if "logado" not in st.session_state:
    st.session_state.logado = False

# Expira a sessão após 30 minutos sem interação.
if st.session_state.logado:
    ultima_atividade = st.session_state.get("ultima_atividade")
    agora = datetime.now()

    if ultima_atividade and agora - ultima_atividade > timedelta(minutes=30):
        st.session_state.logado = False
        st.session_state.pop("ultima_atividade", None)
        st.warning("Sua sessão expirou por inatividade. Faça login novamente.")
        st.rerun()
    else:
        st.session_state.ultima_atividade = agora

if not st.session_state.logado:

    # Esconde a sidebar na tela de login
    st.markdown("""
        <style>
        [data-testid="stSidebar"] {
            display: none;
        }
        [data-testid="collapsedControl"] {
            display: none;
        }
        </style>
    """, unsafe_allow_html=True)

    col1, col2, col3 = st.columns([1, 1.2, 1])

    with col2:
        st.markdown("""
            <div style='text-align: center; padding: 10px 0 30px 0;'>
                <span style='font-size: 48px; font-weight: 900; color: #FF6B00;
                letter-spacing: 3px;'>⚡ ENERGYM FIT</span><br>
                <span style='font-size: 16px; color: #aaaaaa;'>Sistema de Gestão</span>
            </div>
        """, unsafe_allow_html=True)

        usuario = st.text_input("Usuário")
        senha = st.text_input("Senha", type="password")

        cursor.execute(
            "SELECT bloqueado_ate, tentativas FROM controle_login WHERE id = 1"
        )
        controle = cursor.fetchone()
        agora = datetime.now()
        bloqueado_ate = (
            datetime.fromisoformat(controle[0])
            if controle and controle[0]
            else None
        )

        if bloqueado_ate and agora < bloqueado_ate:
            segundos = int((bloqueado_ate - agora).total_seconds())
            minutos = max(1, (segundos + 59) // 60)
            st.error(
                f"Login temporariamente bloqueado por excesso de tentativas. "
                f"Tente novamente em aproximadamente {minutos} minuto(s)."
            )
        else:
            # Se o bloqueio anterior terminou, zera o contador.
            if bloqueado_ate and agora >= bloqueado_ate:
                cursor.execute(
                    "UPDATE controle_login SET tentativas = 0, bloqueado_ate = NULL WHERE id = 1"
                )
                conn.commit()

            if st.button("Entrar"):
                cursor.execute(
                    "SELECT * FROM usuarios WHERE username = ?",
                    (usuario,)
                )
                user = cursor.fetchone()

                senha_correta = False
                if user:
                    try:
                        senha_correta = bcrypt.checkpw(
                            senha.encode("utf-8"),
                            user[2]
                        )
                    except (ValueError, TypeError):
                        senha_correta = False

                if senha_correta:
                    cursor.execute(
                        "UPDATE controle_login SET tentativas = 0, bloqueado_ate = NULL WHERE id = 1"
                    )
                    conn.commit()
                    st.session_state.logado = True
                    st.session_state.ultima_atividade = agora
                    st.success("Login realizado!")
                    st.rerun()
                else:
                    cursor.execute(
                        "UPDATE controle_login SET tentativas = tentativas + 1 WHERE id = 1"
                    )
                    cursor.execute(
                        "SELECT tentativas FROM controle_login WHERE id = 1"
                    )
                    tentativas = cursor.fetchone()[0]

                    if tentativas >= 5:
                        bloqueio = agora + timedelta(minutes=5)
                        cursor.execute(
                            "UPDATE controle_login SET bloqueado_ate = ? WHERE id = 1",
                            (bloqueio.isoformat(timespec="seconds"),)
                        )
                        conn.commit()
                        st.error(
                            "Foram realizadas 5 tentativas incorretas. "
                            "O login ficará bloqueado por 5 minutos."
                        )
                    else:
                        conn.commit()
                        restantes = 5 - tentativas
                        st.error(
                            f"Usuário ou senha incorretos. "
                            f"Restam {restantes} tentativa(s) antes do bloqueio."
                        )

        st.divider()
        with st.expander("🔑 Esqueci minha senha", expanded=False):
            st.write(
                "Use a chave de recuperação configurada pelo responsável pelo sistema "
                "para cadastrar uma nova senha de administrador."
            )
            chave_configurada = obter_chave_recuperacao()
            if not chave_configurada:
                st.warning(
                    "A recuperação ainda não foi configurada. Defina a variável "
                    "ADMIN_RECOVERY_KEY no computador onde o sistema é executado."
                )
            elif len(str(chave_configurada)) < 32:
                st.error(
                    "A chave ADMIN_RECOVERY_KEY precisa ter pelo menos 32 caracteres. "
                    "Atualize a configuração antes de usar a recuperação."
                )
            else:
                with st.form("form_recuperar_senha"):
                    chave_informada = st.text_input(
                        "Chave de recuperação", type="password"
                    )
                    nova_senha_rec = st.text_input(
                        "Nova senha", type="password"
                    )
                    confirmar_senha_rec = st.text_input(
                        "Confirmar nova senha", type="password"
                    )
                    recuperar = st.form_submit_button("Redefinir senha")

                if recuperar:
                    cursor.execute(
                        "SELECT tentativas, bloqueado_ate FROM controle_recuperacao WHERE id = 1"
                    )
                    controle_rec = cursor.fetchone()
                    agora_rec = datetime.now()
                    bloqueio_rec = (
                        datetime.fromisoformat(controle_rec[1])
                        if controle_rec and controle_rec[1]
                        else None
                    )

                    if bloqueio_rec and agora_rec < bloqueio_rec:
                        minutos_rec = max(
                            1, int((bloqueio_rec - agora_rec).total_seconds() + 59) // 60
                        )
                        st.error(
                            f"Recuperação bloqueada. Tente novamente em aproximadamente {minutos_rec} minuto(s)."
                        )
                    elif not hmac.compare_digest(
                        str(chave_informada), str(chave_configurada)
                    ):
                        tentativas_rec = (controle_rec[0] if controle_rec else 0) + 1
                        if tentativas_rec >= 5:
                            bloqueio_novo = agora_rec + timedelta(minutes=15)
                            cursor.execute(
                                "UPDATE controle_recuperacao SET tentativas = 0, bloqueado_ate = ? WHERE id = 1",
                                (bloqueio_novo.isoformat(timespec="seconds"),)
                            )
                            conn.commit()
                            st.error("Chave incorreta. Recuperação bloqueada por 15 minutos.")
                        else:
                            cursor.execute(
                                "UPDATE controle_recuperacao SET tentativas = ?, bloqueado_ate = NULL WHERE id = 1",
                                (tentativas_rec,)
                            )
                            conn.commit()
                            st.error(
                                f"Chave incorreta. Restam {5 - tentativas_rec} tentativa(s)."
                            )
                    elif not nova_senha_rec or not confirmar_senha_rec:
                        st.warning("Preencha a nova senha e a confirmação.")
                    elif nova_senha_rec != confirmar_senha_rec:
                        st.error("A nova senha e a confirmação não coincidem.")
                    elif len(nova_senha_rec) < 12:
                        st.warning("A nova senha deve ter pelo menos 12 caracteres.")
                    else:
                        novo_hash_rec = bcrypt.hashpw(
                            nova_senha_rec.encode("utf-8"), bcrypt.gensalt()
                        )
                        cursor.execute(
                            "UPDATE usuarios SET senha = ? WHERE username = ?",
                            (novo_hash_rec, "admin")
                        )
                        cursor.execute(
                            "UPDATE controle_recuperacao SET tentativas = 0, bloqueado_ate = NULL WHERE id = 1"
                        )
                        conn.commit()
                        st.success(
                            "Senha do administrador redefinida. Agora entre com a nova senha."
                        )

    st.stop()

# MENU
menu = st.sidebar.radio("Menu", [
    "Dashboard",
    "Cadastrar Aluno",
    "Registrar Pagamento",
    "Ver Alunos",
    "Ficha do Aluno",
    "Medidas Corporais",
    "Histórico de Pagamentos",
    "Inadimplentes",
    "Alterar Senha",
    "Backup do Banco",
    "Privacidade e LGPD"
])

# BOTÃO DE LOGOUT

if st.sidebar.button("🚪 Sair"):
    st.session_state.logado = False
    st.session_state.pop("ultima_atividade", None)
    st.rerun()

# DASHBOARD
if menu == "Dashboard":
    st.subheader("📊 Visão Geral")

    alunos_df = pd.read_sql("SELECT * FROM alunos", conn)
    pagamentos_df = pd.read_sql("SELECT * FROM pagamentos", conn)

    total_alunos = len(alunos_df)
    pagamentos_df["data_pagamento"] = pd.to_datetime(
        pagamentos_df["data_pagamento"]
    )

    mes_atual = datetime.now().month
    ano_atual = datetime.now().year

    pagamentos_mes = pagamentos_df[
        (pagamentos_df["data_pagamento"].dt.month == mes_atual) &
        (pagamentos_df["data_pagamento"].dt.year == ano_atual)
    ]

    receita_mes = pagamentos_mes["valor"].sum()

    hoje = datetime.now()

    inadimplentes_query = """
    SELECT COUNT(*) as total
    FROM (
        SELECT a.id, MAX(p.proximo_vencimento) as ultimo_vencimento
        FROM alunos a
        LEFT JOIN pagamentos p ON a.id = p.aluno_id
        GROUP BY a.id
    )
    WHERE ultimo_vencimento < ? OR ultimo_vencimento IS NULL
    """

    inadimplentes = pd.read_sql(
        inadimplentes_query,
        conn,
        params=(hoje.strftime("%Y-%m-%d"),)
    )["total"].values[0]

    col1, col2, col3 = st.columns(3)
    col1.metric("👥 Alunos", total_alunos)
    col2.metric("💰 Receita do mês", f"R$ {receita_mes:.2f}")
    col3.metric("⚠️ Inadimplentes", inadimplentes)

    # GRÁFICO DE RECEITA MENSAL
    st.markdown("---")
    st.markdown("#### 📈 Receita dos últimos 6 meses")

    grafico_query = """
    SELECT
        strftime('%Y-%m', data_pagamento) as mes,
        SUM(valor) as total
    FROM pagamentos
    GROUP BY mes
    ORDER BY mes DESC
    LIMIT 6
    """

    grafico_df = pd.read_sql(grafico_query, conn)

    if grafico_df.empty:
        st.info("Nenhum pagamento registrado ainda.")
    else:
        # Inverte a ordem pra ficar do mais antigo pro mais recente
        grafico_df = grafico_df.iloc[::-1].reset_index(drop=True)

        # Formata o mês pra ficar mais legível (ex: 2026-06 → Jun/2026)
        grafico_df["mes"] = pd.to_datetime(
            grafico_df["mes"]
        ).dt.strftime("%b/%Y")

        # Define o mês como índice pro gráfico
        grafico_df = grafico_df.set_index("mes")

        col_graf1, col_graf2, col_graf3 = st.columns([0.5, 3, 0.5])
        with col_graf2:
            st.bar_chart(grafico_df["total"], height=250)

# CADASTRO
elif menu == "Cadastrar Aluno":
    st.subheader("➕ Novo Aluno")


    st.markdown("#### 👤 Informações Pessoais")
    col1, col2 = st.columns(2)
    nome = col1.text_input("Nome completo")
    telefone = col2.text_input("Telefone")

    col3, col4, col5, col6_data = st.columns([1.2, 0.8, 1, 1])
    data_nascimento = col3.text_input(
        "Data de nascimento",
        placeholder="DD/MM/AAAA",
        max_chars=10,
        help="Formato: DD/MM/AAAA",
        key="cad_data_nascimento"
    )
    idade_cadastro, idade_cadastro_texto = calcular_idade(data_nascimento)
    col4.markdown("**Idade**")
    if idade_cadastro is not None:
        col4.success(idade_cadastro_texto)
    elif data_nascimento.strip():
        col4.warning(idade_cadastro_texto)
    else:
        col4.caption("Aguardando data")
    genero = col5.selectbox("Gênero", ["Masculino", "Feminino", "Outro"])
    peso = col6_data.text_input("Peso (kg)", placeholder="Ex: 75.5")

    objetivo = st.text_input(
        "Objetivo", placeholder="Ex: Ganho de massa, emagrecimento...")

    st.markdown("---")
    st.markdown("#### 🏥 Informações de Saúde (Anamnese)")

    col6, col7 = st.columns([1, 3])
    historico_medico = col6.checkbox(
        "Histórico médico? (diabetes, hipertensão, problemas cardíacos...)")
    historico_medico_obs = col7.text_input(
        "Observações do histórico médico")

    col8, col9 = st.columns([1, 3])
    medicamentos = col8.checkbox("Uso de medicamentos controlados?")
    medicamentos_obs = col9.text_input("Quais medicamentos?")

    condicionamento = st.selectbox(
        "Nível de condicionamento físico atual",
        ["Sedentário", "Iniciante", "Ativo", "Atleta"]
    )
    condicionamento_obs = st.text_input(
        "Observações sobre condicionamento",
        placeholder="Detalhes adicionais..."
    )

    st.markdown("---")
    st.markdown("#### 🔐 Registro de autorização e aviso de privacidade")
    st.caption(
        "Antes de registrar informações de saúde, explique ao aluno quais dados serão guardados, "
        "para qual finalidade, quem terá acesso e como ele poderá solicitar correção ou exclusão. "
        "Não marque esta opção sem ter feito essa comunicação e obtido a autorização adequada."
    )
    confirmacao_privacidade = st.checkbox(
        "Confirmo que o aluno recebeu o aviso de privacidade e autorizou especificamente "
        "o registro dos dados de saúde preenchidos neste cadastro."
    )

    submit = st.button("✅ Cadastrar Aluno")

    if submit:
        if data_nascimento.strip() and idade_cadastro is None:
            st.error("Corrija a data de nascimento antes de cadastrar o aluno.")
        elif not nome.strip() or not telefone.strip():
            st.warning("Nome e telefone são obrigatórios!")
        elif (peso.strip() or historico_medico or historico_medico_obs.strip() or medicamentos
              or medicamentos_obs.strip() or condicionamento_obs.strip()) and not confirmacao_privacidade:
            st.error(
                "Para registrar informações de saúde, confirme primeiro que o aluno "
                "recebeu o aviso de privacidade e autorizou esse tratamento."
            )
        else:
            data_inscricao = datetime.now().strftime("%Y-%m-%d")
            possui_dados_saude = bool(
                peso.strip() or historico_medico or historico_medico_obs.strip() or medicamentos
                or medicamentos_obs.strip() or condicionamento_obs.strip()
            )
            data_consentimento = (
                datetime.now().isoformat(timespec="seconds") if possui_dados_saude else None
            )
            cursor.execute("""
                INSERT INTO alunos (
                    nome, telefone, data_inscricao,
                    data_nascimento, genero, peso, objetivo,
                    historico_medico, historico_medico_obs,
                    medicamentos, medicamentos_obs,
                    condicionamento, condicionamento_obs,
                    consentimento_saude, data_consentimento_saude, versao_aviso_privacidade
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                nome.strip(), telefone.strip(), data_inscricao,
                data_nascimento, genero, peso, objetivo,
                int(historico_medico), historico_medico_obs,
                int(medicamentos), medicamentos_obs,
                condicionamento, condicionamento_obs,
                int(possui_dados_saude), data_consentimento,
                "2026-11-08-v1" if possui_dados_saude else None
            ))
            conn.commit()
            st.success(f"Aluno '{nome}' cadastrado com sucesso!")

# PAGAMENTO
elif menu == "Registrar Pagamento":
    st.subheader("💳 Registrar Pagamento")

    alunos = pd.read_sql("SELECT * FROM alunos", conn)

    if not alunos.empty:
        aluno_nome = st.selectbox("Aluno", alunos["nome"])
        aluno_id = alunos[alunos["nome"] == aluno_nome]["id"].values[0]

        # Selectbox com os planos disponíveis
        plano_nome = st.selectbox("Plano", list(PLANOS.keys()))
        plano = PLANOS[plano_nome]

        forma_pagamento = st.selectbox(
            "Forma de Pagamento",
            ["Dinheiro 💵", "Pix 📲", "Cartão 💳"]
        )
        # Mostra o valor e duração do plano selecionado
        col1, col2 = st.columns(2)
        col1.info(f"💰 Valor: R$ {plano['valor']:.2f}")
        col2.info(f"📅 Duração: {plano['dias']} dia(s)")

        if st.button("Registrar pagamento"):
            hoje = datetime.now()
            proximo = hoje + timedelta(days=plano["dias"])

            cursor.execute("""
                INSERT INTO pagamentos (
                    aluno_id,
                    data_pagamento,
                    proximo_vencimento,
                    valor,
                    plano,
                    forma_pagamento
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                int(aluno_id),
                hoje.strftime("%Y-%m-%d"),
                proximo.strftime("%Y-%m-%d"),
                plano["valor"],
                plano_nome,
                forma_pagamento
            ))

            conn.commit()
            st.success(
                f"Pagamento registrado! Próximo vencimento: {proximo.strftime('%d/%m/%Y')}"
            )

    else:
        st.warning("Nenhum aluno cadastrado.")


# LISTA

elif menu == "Ver Alunos":
    st.subheader("📋 Lista de Alunos")

    aba1, aba2 = st.tabs(["📋 Lista", "✏️ Editar / Excluir"])

    # ABA 1 — lista com busca e filtro
    with aba1:
        col_busca, col_filtro = st.columns([2, 1])

        busca = col_busca.text_input(
            "🔍 Buscar por nome",
            placeholder="Digite o nome do aluno..."
        )

        filtro = col_filtro.selectbox(
            "📌 Filtrar por status",
            ["Todos", "Em dia", "Inadimplentes", "Nunca pagou"]
        )

        # Busca todos os alunos com o último vencimento
        query_lista = """
        SELECT
            a.id,
            a.nome,
            a.telefone,
            a.data_inscricao,
            MAX(p.proximo_vencimento) as vencimento
        FROM alunos a
        LEFT JOIN pagamentos p ON a.id = p.aluno_id
        GROUP BY a.id
        """

        df = pd.read_sql(query_lista, conn)
        hoje = datetime.now()

        # Classifica cada aluno com um status
        def classificar(venc):
            if pd.isna(venc):
                return "Nunca pagou"
            elif pd.to_datetime(venc) < hoje:
                return "Inadimplentes"
            else:
                return "Em dia"

        df["status"] = df["vencimento"].apply(classificar)

        # Aplica o filtro de busca por nome
        if busca:
            df = df[df["nome"].str.contains(busca, case=False, na=False)]

        # Aplica o filtro de status
        if filtro != "Todos":
            df = df[df["status"] == filtro]

        if df.empty:
            st.warning("Nenhum aluno encontrado.")
        else:
            # Mostra a tabela sem a coluna de vencimento e id
            st.dataframe(
                df[["nome", "telefone", "data_inscricao", "status"]],
                use_container_width=True
            )

    # ABA 2 — editar e excluir
    with aba2:
        df_todos = pd.read_sql("SELECT * FROM alunos", conn)

        if df_todos.empty:
            st.warning("Nenhum aluno cadastrado.")
        else:
            aluno_nome = st.selectbox("Selecione o aluno", df_todos["nome"])
            aluno = df_todos[df_todos["nome"] == aluno_nome].iloc[0]

            st.markdown("#### 👤 Informações Pessoais")
            col1, col2 = st.columns(2)
            novo_nome = col1.text_input(
                "Nome", value=str(aluno["nome"] or ""),
                key=f"edit_nome_{int(aluno['id'])}"
            )
            novo_telefone = col2.text_input(
                "Telefone", value=str(aluno["telefone"] or ""),
                key=f"edit_telefone_{int(aluno['id'])}"
            )

            col3, col4, col5, col6_data = st.columns([1.2, 0.8, 1, 1])
            novo_nascimento = col3.text_input(
                "Data de nascimento",
                value=str(aluno.get("data_nascimento") or ""),
                key=f"edit_nascimento_{int(aluno['id'])}"
            )
            idade_edicao, idade_edicao_texto = calcular_idade(novo_nascimento)
            col4.markdown("**Idade**")
            if idade_edicao is not None:
                col4.success(idade_edicao_texto)
            elif novo_nascimento.strip():
                col4.warning(idade_edicao_texto)
            else:
                col4.caption("Aguardando data")
            novo_genero = col5.selectbox(
                "Gênero",
                ["Masculino", "Feminino", "Outro"],
                index=["Masculino", "Feminino",
                       "Outro"].index(aluno["genero"])
                if aluno.get("genero") in ["Masculino", "Feminino", "Outro"] else 0,
                key=f"edit_genero_{int(aluno['id'])}"
            )
            novo_peso = col6_data.text_input(
                "Peso (kg)", value=str(aluno.get("peso") or ""),
                key=f"edit_peso_{int(aluno['id'])}"
            )
            novo_objetivo = st.text_input(
                "Objetivo", value=str(aluno.get("objetivo") or ""),
                key=f"edit_objetivo_{int(aluno['id'])}"
            )

            st.markdown("---")
            st.markdown("#### 🏥 Anamnese")

            col6, col7 = st.columns([1, 3])
            novo_hist = col6.checkbox(
                "Histórico médico?", value=bool(aluno.get("historico_medico")),
                key=f"edit_hist_{int(aluno['id'])}")
            novo_hist_obs = col7.text_input("Observações histórico", value=str(
                aluno.get("historico_medico_obs") or ""),
                key=f"edit_hist_obs_{int(aluno['id'])}"
            )

            col8, col9 = st.columns([1, 3])
            novo_med = col8.checkbox(
                "Medicamentos controlados?", value=bool(aluno.get("medicamentos")),
                key=f"edit_med_{int(aluno['id'])}")
            novo_med_obs = col9.text_input(
                "Quais medicamentos?", value=str(aluno.get("medicamentos_obs") or ""),
                key=f"edit_med_obs_{int(aluno['id'])}"
            )

            novo_cond = st.selectbox(
                "Condicionamento físico",
                ["Sedentário", "Iniciante", "Ativo", "Atleta"],
                index=["Sedentário", "Iniciante", "Ativo",
                       "Atleta"].index(aluno["condicionamento"])
                if aluno.get("condicionamento") in ["Sedentário", "Iniciante", "Ativo", "Atleta"] else 0,
                key=f"edit_cond_{int(aluno['id'])}"
            )
            novo_cond_obs = st.text_input("Observações condicionamento", value=str(
                aluno.get("condicionamento_obs") or ""),
                key=f"edit_cond_obs_{int(aluno['id'])}"
            )

            st.caption(
                "Para incluir ou alterar informações de saúde, confirme que o aluno "
                "recebeu o aviso de privacidade e autorizou esse registro."
            )
            confirmar_saude_edicao = st.checkbox(
                "Autorização para dados de saúde confirmada com o aluno",
                value=bool(aluno.get("consentimento_saude", 0)),
                key=f"consent_edicao_{int(aluno['id'])}"
            )

            col_btn1, col_btn2 = st.columns(2)
            salvar = col_btn1.button("💾 Salvar alterações")
            excluir = col_btn2.button("🗑️ Excluir aluno")

            # SALVAR
            if salvar:
                if novo_nascimento.strip() and idade_edicao is None:
                    st.error("Corrija a data de nascimento antes de salvar as alterações.")
                elif not novo_nome or not novo_telefone:
                    st.warning("Preencha nome e telefone!")
                elif (novo_peso.strip() or novo_hist or novo_hist_obs.strip() or novo_med
                      or novo_med_obs.strip() or novo_cond_obs.strip()) and not confirmar_saude_edicao:
                    st.error(
                        "Confirme a autorização do aluno antes de salvar informações de saúde."
                    )
                else:
                    consentimento_registrado = bool(
                        confirmar_saude_edicao or aluno.get("consentimento_saude", 0)
                    )
                    data_consentimento = aluno.get("data_consentimento_saude")
                    versao_aviso = aluno.get("versao_aviso_privacidade")
                    if confirmar_saude_edicao and not aluno.get("consentimento_saude", 0):
                        data_consentimento = datetime.now().isoformat(timespec="seconds")
                        versao_aviso = "2026-11-08-v1"
                    cursor.execute("""
                        UPDATE alunos SET
                            nome = ?, telefone = ?,
                            data_nascimento = ?, genero = ?, peso = ?, objetivo = ?,
                            historico_medico = ?, historico_medico_obs = ?,
                            medicamentos = ?, medicamentos_obs = ?,
                            condicionamento = ?, condicionamento_obs = ?,
                            consentimento_saude = ?, data_consentimento_saude = ?,
                            versao_aviso_privacidade = ?
                        WHERE id = ?
                    """, (
                        novo_nome, novo_telefone,
                        novo_nascimento, novo_genero, novo_peso, novo_objetivo,
                        int(novo_hist), novo_hist_obs,
                        int(novo_med), novo_med_obs,
                        novo_cond, novo_cond_obs,
                        int(consentimento_registrado), data_consentimento, versao_aviso,
                        int(aluno["id"])
                    ))
                    conn.commit()
                    st.success(f"Aluno '{novo_nome}' atualizado com sucesso!")
                    st.rerun()

            # EXCLUIR — confirmação em duas etapas
            if excluir:
                st.session_state["confirmando_exclusao"] = True
                st.session_state["aluno_para_excluir_id"] = int(aluno["id"])
                st.session_state["aluno_para_excluir_nome"] = aluno_nome

            if st.session_state.get("confirmando_exclusao"):
                nome_confirmacao = st.session_state["aluno_para_excluir_nome"]
                st.warning(
                    f"⚠️ Tem certeza que deseja excluir **{nome_confirmacao}**? Essa ação não pode ser desfeita.")

                col_sim, col_nao = st.columns(2)

                if col_sim.button("✅ Sim, excluir"):
                    aluno_id_excluir = st.session_state["aluno_para_excluir_id"]
                    cursor.execute(
                        "DELETE FROM pagamentos WHERE aluno_id = ?", (aluno_id_excluir,))
                    cursor.execute(
                        "DELETE FROM medidas WHERE aluno_id = ?", (aluno_id_excluir,))
                    cursor.execute(
                        "DELETE FROM alunos WHERE id = ?", (aluno_id_excluir,))
                    conn.commit()
                    st.session_state["confirmando_exclusao"] = False
                    st.success(
                        f"Aluno '{nome_confirmacao}' excluído com sucesso!")
                    st.rerun()

                if col_nao.button("❌ Cancelar"):
                    st.session_state["confirmando_exclusao"] = False
                    st.rerun()

# FICHA DO ALUNO
elif menu == "Ficha do Aluno":
    st.subheader("📋 Ficha do Aluno")

    alunos = pd.read_sql("SELECT * FROM alunos", conn)

    if alunos.empty:
        st.warning("Nenhum aluno cadastrado.")
    else:
        aluno_nome = st.selectbox("Selecione o aluno", alunos["nome"])
        aluno = alunos[alunos["nome"] == aluno_nome].iloc[0]

        st.markdown("---")

        # INFORMAÇÕES PESSOAIS
        st.markdown("#### 👤 Informações Pessoais")
        col1, col2, col3 = st.columns(3)
        col1.markdown(f"**Nome:** {aluno['nome']}")
        col1.markdown(f"**Telefone:** {aluno['telefone']}")
        # Calcula a idade
        data_nasc_str = aluno.get('data_nascimento')
        if pd.isna(data_nasc_str) or not str(data_nasc_str).strip():
            data_nasc_str = None  # sem data cadastrada
        idade_texto = "—"
        if data_nasc_str:
            idade_calculada, texto_idade = calcular_idade(data_nasc_str)
            idade_texto = (
                texto_idade if idade_calculada is not None else "Data inválida"
            )

        col2.markdown(f"**Data de nascimento:** {data_nasc_str or '—'}")
        col2.markdown(f"**Idade:** {idade_texto}")
        col2.markdown(f"**Gênero:** {aluno.get('genero') or '—'}")
        col3.markdown(f"**Peso:** {aluno.get('peso') or '—'} kg")
        col3.markdown(f"**Objetivo:** {aluno.get('objetivo') or '—'}")

        st.markdown("---")

        # INFORMAÇÕES DE SAÚDE
        st.markdown("#### 🏥 Informações de Saúde (Anamnese)")
        consentiu = bool(aluno.get("consentimento_saude", 0))
        if consentiu:
            st.success(
                "Registro de autorização confirmado em: "
                f"{aluno.get('data_consentimento_saude') or 'data não disponível'}"
            )
        else:
            st.warning(
                "Não há confirmação registrada de autorização para os dados de saúde. "
                "Verifique a documentação antes de utilizar essas informações."
            )

        # Histórico médico
        tem_hist = bool(aluno.get("historico_medico"))
        st.markdown(
            f"**Histórico médico:** {'✅ Sim' if tem_hist else '❌ Não'}")
        if tem_hist and aluno.get("historico_medico_obs"):
            st.info(f"📝 {aluno['historico_medico_obs']}")

        # Medicamentos
        tem_med = bool(aluno.get("medicamentos"))
        st.markdown(
            f"**Medicamentos controlados:** {'✅ Sim' if tem_med else '❌ Não'}")
        if tem_med and aluno.get("medicamentos_obs"):
            st.info(f"📝 {aluno['medicamentos_obs']}")

        # Condicionamento
        st.markdown(
            f"**Condicionamento físico:** {aluno.get('condicionamento') or '—'}")
        if aluno.get("condicionamento_obs"):
            st.info(f"📝 {aluno['condicionamento_obs']}")

        st.markdown("---")

        # ÚLTIMA MEDIÇÃO
        st.markdown("#### 📏 Última Medição Corporal")

        ultima_medida = pd.read_sql("""
            SELECT * FROM medidas
            WHERE aluno_id = ?
            ORDER BY data_medicao DESC
            LIMIT 1
        """, conn, params=(int(aluno["id"]),))

        if ultima_medida.empty:
            st.warning("Nenhuma medição registrada ainda.")
        else:
            m = ultima_medida.iloc[0]
            st.caption(f"Registrada em: {m['data_medicao']}")
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Ombro", f"{m['ombro']} cm")
            col1.metric("Bíceps", f"{m['biceps']} cm")
            col2.metric("Peito", f"{m['peito']} cm")
            col2.metric("Cintura", f"{m['cintura']} cm")
            col3.metric("Quadríceps", f"{m['quadriceps']} cm")
            col3.metric("Glúteo", f"{m['gluteo']} cm")
            col4.metric("Panturrilha", f"{m['panturrilha']} cm")

# MEDIDAS CORPORAIS
elif menu == "Medidas Corporais":
    st.subheader("📏 Medidas Corporais")

    alunos = pd.read_sql("SELECT * FROM alunos", conn)

    if alunos.empty:
        st.warning("Nenhum aluno cadastrado.")
    else:
        aluno_nome = st.selectbox("Selecione o aluno", alunos["nome"])
        aluno_id = alunos[alunos["nome"] == aluno_nome]["id"].values[0]

        aba1, aba2 = st.tabs(["📊 Histórico", "➕ Nova Medição"])

        # ABA 1 — histórico de medições
        with aba1:
            historico_med = pd.read_sql("""
                SELECT
                    data_medicao AS "Data",
                    ombro AS "Ombro (cm)",
                    biceps AS "Bíceps (cm)",
                    peito AS "Peito (cm)",
                    cintura AS "Cintura (cm)",
                    quadriceps AS "Quadríceps (cm)",
                    gluteo AS "Glúteo (cm)",
                    panturrilha AS "Panturrilha (cm)"
                FROM medidas
                WHERE aluno_id = ?
                ORDER BY data_medicao DESC
            """, conn, params=(int(aluno_id),))

            if historico_med.empty:
                st.warning("Nenhuma medição registrada ainda.")
            else:
                st.dataframe(historico_med, use_container_width=True)

                # Gráfico de evolução da cintura como exemplo
                st.markdown("---")
                st.markdown("#### 📈 Evolução da Cintura")

                evolucao = pd.read_sql("""
                    SELECT data_medicao as data, cintura
                    FROM medidas
                    WHERE aluno_id = ?
                    ORDER BY data_medicao ASC
                """, conn, params=(int(aluno_id),))

                if len(evolucao) > 1:
                    evolucao = evolucao.set_index("data")
                    st.line_chart(evolucao["cintura"])
                else:
                    st.info("Registre pelo menos 2 medições para ver a evolução.")

        # ABA 2 — nova medição
        with aba2:
            with st.form("form_medidas"):
                st.markdown("#### Insira as medidas em centímetros")

                col1, col2, col3 = st.columns(3)
                ombro = col1.number_input(
                    "Ombro (cm)", min_value=0.0, step=0.1)
                biceps = col2.number_input(
                    "Bíceps (cm)", min_value=0.0, step=0.1)
                peito = col3.number_input(
                    "Peito (cm)", min_value=0.0, step=0.1)

                col4, col5, col6 = st.columns(3)
                cintura = col4.number_input(
                    "Cintura (cm)", min_value=0.0, step=0.1)
                quadriceps = col5.number_input(
                    "Quadríceps (cm)", min_value=0.0, step=0.1)
                gluteo = col6.number_input(
                    "Glúteo (cm)", min_value=0.0, step=0.1)

                panturrilha = st.number_input(
                    "Panturrilha (cm)", min_value=0.0, step=0.1)

                salvar_med = st.form_submit_button("💾 Salvar medições")

            if salvar_med:
                cursor.execute(
                    "SELECT consentimento_saude FROM alunos WHERE id = ?",
                    (int(aluno_id),)
                )
                autorizacao = cursor.fetchone()
                if not autorizacao or not autorizacao[0]:
                    st.error(
                        "Antes de registrar medidas corporais, confirme com o aluno "
                        "que ele recebeu o aviso de privacidade e autorizou esse registro. "
                        "Faça essa confirmação na aba Editar / Excluir em Ver Alunos."
                    )
                    st.stop()

                data_medicao = datetime.now().strftime("%Y-%m-%d")
                cursor.execute("""
                    INSERT INTO medidas (
                        aluno_id, data_medicao,
                        ombro, biceps, peito, cintura,
                        quadriceps, gluteo, panturrilha
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    int(aluno_id), data_medicao,
                    ombro, biceps, peito, cintura,
                    quadriceps, gluteo, panturrilha
                ))
                conn.commit()
                st.success("Medições salvas com sucesso!")
                st.rerun()

# HISTÓRICO DE PAGAMENTOS

elif menu == "Histórico de Pagamentos":
    st.subheader("📜 Histórico de Pagamentos")

    alunos = pd.read_sql("SELECT * FROM alunos", conn)

    if alunos.empty:
        st.warning("Nenhum aluno cadastrado.")
    else:
        # Selectbox pra escolher o aluno
        aluno_nome = st.selectbox("Selecione o aluno", alunos["nome"])
        aluno_id = alunos[alunos["nome"] == aluno_nome]["id"].values[0]

        # Busca os pagamentos daquele aluno específico
        query = """
        SELECT
            data_pagamento AS "Data do Pagamento",
            plano AS "Plano",
            forma_pagamento AS "Forma de Pagamento",
            proximo_vencimento AS "Próximo Vencimento",
            valor AS "Valor (R$)"
        FROM pagamentos
        WHERE aluno_id = ?
        ORDER BY data_pagamento DESC
        """

        historico = pd.read_sql(query, conn, params=(int(aluno_id),))

        if historico.empty:
            st.warning(
                f"{aluno_nome} ainda não possui pagamentos registrados.")
        else:
            # Tabela com o histórico
            st.dataframe(historico, use_container_width=True)

            st.markdown("---")

            # Resumo financeiro
            total_pago = historico["Valor (R$)"].sum()
            total_pagamentos = len(historico)

            col1, col2 = st.columns(2)
            col1.metric("💰 Total pago", f"R$ {total_pago:.2f}")
            col2.metric("📅 Pagamentos realizados", total_pagamentos)

# INADIMPLENTES

elif menu == "Inadimplentes":
    st.subheader("📊 Status dos Alunos")

    query = """
    SELECT a.nome, a.telefone, MAX(p.proximo_vencimento) as vencimento
    FROM alunos a
    LEFT JOIN pagamentos p ON a.id = p.aluno_id
    GROUP BY a.id
    """

    df = pd.read_sql(query, conn)
    hoje = datetime.now()

    for _, row in df.iterrows():
        nome = row["nome"]
        telefone = row["telefone"]
        venc = row["vencimento"]

        # 📌 Caso nunca tenha pago

        if pd.isna(venc):
            mensagem = f"Olá {nome}, você ainda não possui pagamento registrado. Regularize sua mensalidade 😉"
            link = gerar_link_whatsapp(telefone, mensagem)

            st.error(f"🔴 {nome} - Nunca pagou")
            st.link_button("📩 Cobrar no WhatsApp", link)
            st.divider()
            continue

        # 📌 Converter data com segurança

        try:
            vencimento = datetime.strptime(str(venc), "%Y-%m-%d")
        except ValueError:
            st.error(f"Erro com data de {nome}")
            continue

        dias_restantes = (vencimento - hoje).days

        # 🔴 Atrasado

        if vencimento < hoje:
            mensagem = f"Olá {nome}, sua mensalidade está vencida desde {vencimento.strftime('%d/%m/%Y')}. Regularize por favor 😉"
            link = gerar_link_whatsapp(telefone, mensagem)

            st.error(
                f"🔴 {nome} - Atrasado (vencido em {vencimento.strftime('%d/%m/%Y')})")
            st.link_button("📩 Cobrar no WhatsApp", link)

        # 🟡 Vence em breve

        elif dias_restantes <= 5:
            mensagem = f"Olá {nome}, sua mensalidade vence em {dias_restantes} dias. Fique atento 😉"
            link = gerar_link_whatsapp(telefone, mensagem)

            st.warning(f"🟡 {nome} - Vence em {dias_restantes} dias")
            st.link_button("📩 Lembrar no WhatsApp", link)

        # 🟢 Em dia

        else:
            st.success(f"🟢 {nome} - Em dia (vence em {dias_restantes} dias)")

        st.divider()

# ALTERAR SENHA
elif menu == "Alterar Senha":
    st.subheader("🔒 Alterar Senha")

    with st.form("form_senha"):
        senha_atual = st.text_input("Senha atual", type="password")
        nova_senha = st.text_input("Nova senha", type="password")
        confirmar_senha = st.text_input(
            "Confirmar nova senha", type="password")

        salvar = st.form_submit_button("💾 Salvar nova senha")

    if salvar:
        # Verifica se algum campo tá vazio
        if not senha_atual or not nova_senha or not confirmar_senha:
            st.warning("Preencha todos os campos!")

        # Verifica se a nova senha e a confirmação batem
        elif nova_senha != confirmar_senha:
            st.error("A nova senha e a confirmação não coincidem!")

        # Exige uma senha mais forte
        elif len(nova_senha) < 12:
            st.warning("A nova senha deve ter pelo menos 12 caracteres!")

        else:
            # Busca o usuário admin no banco
            cursor.execute(
                "SELECT * FROM usuarios WHERE username = ?",
                ("admin",)
            )
            user = cursor.fetchone()

            # Verifica se o administrador existe e se a senha está correta
            if user is None:
                st.error("Usuário administrador não encontrado.")
            elif not bcrypt.checkpw(senha_atual.encode("utf-8"), user[2]):
                st.error("Senha atual incorreta!")
            else:
                # Gera o hash da nova senha e salva no banco
                novo_hash = bcrypt.hashpw(
                    nova_senha.encode('utf-8'),
                    bcrypt.gensalt()
                )
                cursor.execute(
                    "UPDATE usuarios SET senha = ? WHERE username = ?",
                    (novo_hash, "admin")
                )
                conn.commit()
                st.success("Senha alterada com sucesso!")


# BACKUP, RESTAURAÇÃO E PRIVACIDADE
elif menu == "Backup do Banco":
    st.subheader("💾 Backup e restauração do banco de dados")
    st.write(
        "O sistema cria automaticamente um backup diário quando é iniciado "
        "pela primeira vez no dia. São mantidas as 30 cópias automáticas mais recentes."
    )

    st.info(
        f"Os backups ficam na pasta: {PASTA_BACKUPS.resolve()}\n\n"
        "O backup automático depende de o sistema ser aberto naquele dia. "
        "Ele não é um agendador que roda com o aplicativo fechado."
    )

    st.warning(
        "Os arquivos de backup contêm dados pessoais, informações de saúde "
        "e registros financeiros dos alunos. Mantenha-os protegidos, não os "
        "envie ao GitHub e não os compartilhe por WhatsApp ou links públicos."
    )

    if st.button("Criar backup manual agora"):
        try:
            PASTA_BACKUPS.mkdir(parents=True, exist_ok=True)
            nome = "academia_manual_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".db"
            destino = criar_backup(PASTA_BACKUPS / nome)
            st.success(f"Backup criado: {destino}")
        except (sqlite3.Error, OSError) as erro:
            st.error(f"Não foi possível criar o backup: {erro}")

    st.divider()
    st.subheader("♻️ Restaurar um backup")
    st.warning(
        "A restauração substitui os dados atuais pelos dados do backup escolhido. "
        "Antes disso, o sistema cria uma cópia de segurança do banco atual."
    )

    arquivo_backup = st.file_uploader(
        "Selecione um arquivo de backup (.db)",
        type=["db"],
        help="Selecione um arquivo criado por este sistema."
    )
    confirmar_restauracao = st.checkbox(
        "Confirmo que desejo substituir os dados atuais pelo backup selecionado."
    )

    if st.button(
        "Restaurar backup selecionado",
        disabled=(arquivo_backup is None or not confirmar_restauracao)
    ):
        arquivo_temporario = None
        try:
            PASTA_BACKUPS.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="wb", suffix=".db", delete=False, dir=str(PASTA_BACKUPS)
            ) as temporario:
                temporario.write(arquivo_backup.getbuffer())
                arquivo_temporario = Path(temporario.name)

            valido, mensagem = validar_arquivo_backup(arquivo_temporario)
            if not valido:
                st.error(mensagem)
            else:
                nome_seguranca = (
                    "antes_restauracao_"
                    + datetime.now().strftime("%Y%m%d_%H%M%S")
                    + ".db"
                )
                criar_backup(PASTA_BACKUPS / nome_seguranca)

                origem = sqlite3.connect(str(arquivo_temporario), timeout=30)
                try:
                    origem.backup(conn)
                    conn.commit()
                finally:
                    origem.close()

                st.success(
                    "Restauração concluída. O banco anterior foi preservado na "
                    f"pasta de backups ({nome_seguranca}). O sistema será recarregado."
                )
                st.rerun()
        except (sqlite3.Error, OSError, ValueError) as erro:
            st.error(f"Não foi possível restaurar o backup: {erro}")
        finally:
            if arquivo_temporario and arquivo_temporario.exists():
                try:
                    arquivo_temporario.unlink()
                except OSError:
                    pass

    st.divider()
    st.subheader("🔒 Privacidade e proteção dos dados")
    st.markdown(
        """
        - Cadastre somente informações necessárias para a finalidade do serviço.
        - Restrinja o acesso ao computador e à conta de administrador.
        - Não compartilhe banco de dados, backups ou capturas com dados identificáveis.
        - Mantenha o Windows protegido por senha e atualizado.
        - Guarde cópias externas somente em local confiável e com acesso restrito.
        - Defina com a academia por quanto tempo os dados serão mantidos e como serão
          corrigidos ou excluídos quando deixarem de ser necessários.
        - Informe os alunos, de forma clara, sobre quais dados são coletados, por que
          são usados, quem pode acessá-los e como solicitar correção ou exclusão.
        """
    )
    st.caption(
        "A proteção atual é uma medida técnica básica. O banco e os backups ainda "
        "não são criptografados pelo aplicativo; proteja também o computador e a "
        "pasta do projeto. Esta tela não substitui uma política de privacidade nem "
        "uma avaliação de conformidade com a LGPD."
    )


# AVISO DE PRIVACIDADE E ROTINAS LGPD
elif menu == "Privacidade e LGPD":
    st.subheader("🔐 Privacidade e proteção dos dados dos alunos")
    st.warning(
        "Este texto é um modelo inicial para a academia revisar e adaptar. "
        "Antes de usar com alunos reais, confirme a identidade do controlador, "
        "os contatos e as finalidades efetivas com o responsável pela academia."
    )

    st.markdown("### Aviso de privacidade — modelo para entregar aos alunos")
    st.markdown(
        """
        **Quais dados podem ser registrados?**

        Dados de identificação e contato, inscrição, pagamentos e, quando necessário,
        informações fornecidas pelo aluno sobre saúde, condicionamento físico, peso
        e medidas corporais. Informações de saúde são dados pessoais sensíveis.

        **Para que são utilizados?**

        Para administrar matrícula, contato, cobranças, acompanhamento físico e
        segurança na prestação das atividades da academia, conforme as finalidades
        informadas ao aluno. Não utilize os dados para finalidades incompatíveis.

        **Quem pode acessar?**

        Somente pessoas autorizadas pela academia e que precisem dos dados para
        executar suas funções. Não compartilhe fichas, telas, banco de dados ou
        backups com pessoas não autorizadas.

        **Como solicitar seus direitos?**

        O aluno pode procurar o responsável pela academia para solicitar confirmação
        de tratamento, acesso, correção ou exclusão, quando aplicável. A academia
        deverá verificar a identidade do solicitante e avaliar obrigações legais
        de conservação antes de excluir registros.

        **Por quanto tempo os dados ficam guardados?**

        A academia deve definir e documentar prazos de retenção por categoria de dado,
        considerando a finalidade e eventuais obrigações legais. Não mantenha dados
        indefinidamente sem necessidade.
        """
    )

    st.markdown("### Checklist operacional do responsável")
    st.checkbox("Definir e registrar quem é o responsável pelo tratamento dos dados (controlador).", key="lgpd_controlador")
    st.checkbox("Informar aos alunos as finalidades, os dados coletados e os canais para solicitações.", key="lgpd_aviso")
    st.checkbox("Limitar o acesso ao computador e ao aplicativo a pessoas autorizadas.", key="lgpd_acesso")
    st.checkbox("Definir prazos de retenção e rotina segura de exclusão.", key="lgpd_retencao")
    st.checkbox("Proteger a pasta do projeto e os backups com conta do Windows e permissões restritas.", key="lgpd_pasta")
    st.checkbox("Testar periodicamente backups e restauração sem expor dados reais.", key="lgpd_backup")
    st.checkbox("Orientar funcionários a não fotografar, enviar ou compartilhar fichas e dados de saúde.", key="lgpd_treinamento")

    st.info(
        "Importante: a caixa de confirmação no cadastro registra que a comunicação e a autorização "
        "foram declaradas pelo operador; ela não prova, sozinha, que todos os requisitos legais foram "
        "cumpridos. A academia deve avaliar a base legal adequada para cada finalidade, especialmente "
        "para dados sensíveis, e manter o aviso atualizado."
    )
    st.caption(
        "O ENERGYM FIT ainda não criptografa o conteúdo do banco SQLite nem os backups. "
        "A proteção depende também do Windows, da conta de usuário, das permissões da pasta "
        "e do armazenamento seguro das cópias. Para uso comercial com dados reais, recomenda-se "
        "revisão profissional de privacidade e segurança."
    )