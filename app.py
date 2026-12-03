from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash
from sqlalchemy import select, or_, func
from sqlalchemy.exc import SQLAlchemyError
from banco import tabela_ordem_servico, tabela_usuario, tabela_equipamento, tabela_recurso, tabela_pessoas
from models import db_session, Usuario, Pessoa, Servico, Equipamento, Recursos
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from models import HistoricoLog

app = Flask(__name__)
app.secret_key = "chave-secreta-projeto-final-2026"

# Configuração Flask_Login
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Faça login para acessar"


# Prevenir gargalo "too many connections"
@app.teardown_appcontext
def shutdown_session(exception=None):
    db_session.remove()


# Carregar informações do usuário logado
@login_manager.user_loader
def load_user(user_id):
    return db_session.get(Pessoa, int(user_id))

def roles_required(*papeis_permitidos):
    '''
    Decorator para restringir acesso
    baseado no papel do usuario logado
    '''
    def decorator(f):
        @wraps(f)
        @login_required
        def decorated_function(*args, **kwargs):
            if current_user.papel not in papeis_permitidos:
                flash("Acesso negado: Você não tem permissão para acessar esta página", category='error')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator


# Interface de autenticação
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        senha = request.form.get("senha", "").strip()

        pessoa_sql = select(Pessoa).where(Pessoa.email == email)
        pessoa_resultado = db_session.execute(pessoa_sql).scalar()

        if not pessoa_resultado:
            flash("Falha na autenticação: E-mail não encontrado", "error")
            return redirect(url_for("login"))

        if pessoa_resultado and pessoa_resultado.check_password(senha):
            login_user(pessoa_resultado)
            return redirect(url_for("dashboard"))
        else:
            flash("Falha na autenticação: Senha incorreta", "error")
            return redirect(url_for("login"))

    return render_template(
        "login.html",
        registro=request.args.get("registro")
    )


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


@app.route("/registro", methods=["GET", "POST"])
def registro():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip()
        senha = request.form.get("senha", "").strip()

        if not nome and not email and not senha:
            flash("Preencher todos os campos", "error")
            return redirect(url_for("registro"))
        pessoa_sql = select(Pessoa).where(Pessoa.email == email)
        pessoa_email = db_session.execute(pessoa_sql).scalar_one_or_none()

        if pessoa_email:
            flash("E-mail já cadastrado", "error")
            return redirect(url_for("registro"))
        try:
            nova_pessoa = Pessoa(
                nome=nome,
                email=email
            )
            nova_pessoa.set_password(senha)
            db_session.add(nova_pessoa)
            db_session.commit()
            flash("Usuário cadastrado", "success")
            return redirect(url_for("login"))
        except SQLAlchemyError as e:
            print(f"SQLALchemyError:{e}")
            flash("Erro no banco")
            return redirect(url_for("registro"))
        except Exception as e:
            print(f"Erro ao registrar: {e}")
            flash("Erro ao registrar", category="error")
            return redirect(url_for("registro"))
    return render_template("login.html")


@app.route("/")
def inicio():
    return render_template("inicio.html")


@app.route("/dashboard")
@login_required
def dashboard():
    servicos = tabela_ordem_servico.select_quantidade_total()
    usuarios = tabela_usuario.select_quantidade_total()
    equipamentos = tabela_equipamento.select_quantidade_total()
    recursos = tabela_recurso.select_quantidade_total()

    # Contagem por status da OS
    nao_iniciadas = db_session.execute(
        select(func.count(Servico.id)).where(Servico.status_servico == "Não iniciada")
    ).scalar() or 0

    em_espera = db_session.execute(
        select(func.count(Servico.id)).where(Servico.status_servico == "Em espera")
    ).scalar() or 0

    em_andamento = db_session.execute(
        select(func.count(Servico.id)).where(Servico.status_servico == "Em andamento")
    ).scalar() or 0

    finalizadas = db_session.execute(
        select(func.count(Servico.id)).where(Servico.status_servico == "Finalizada")
    ).scalar() or 0

    canceladas = db_session.execute(
        select(func.count(Servico.id)).where(Servico.status_servico == "Cancelada")
    ).scalar() or 0

    return render_template(
        "dashboard.html",
        total_usuarios=usuarios,
        total_servicos=servicos,
        total_equipamentos=equipamentos,
        total_recursos=recursos,
        nao_iniciadas=nao_iniciadas,
        em_espera=em_espera,
        em_andamento=em_andamento,
        finalizadas=finalizadas,
        canceladas=canceladas,
    )



# --- USUÁRIOS ---
def get_usuarios():
    return db_session.execute(select(Usuario, Servico).outerjoin(Servico, Usuario.servico_id == Servico.id)).all()


@app.route("/pessoas")
@login_required
@roles_required("administrador")
def listar_pessoas():
    termo_busca = request.args.get("busca", "").strip()

    if termo_busca:
        query = select(Pessoa).where(
            or_(
                Pessoa.nome.ilike(f"%{termo_busca}%"),
                Pessoa.email.ilike(f"%{termo_busca}%"),
                Pessoa.papel.ilike(f"%{termo_busca}%"),
            )
        )
        pessoas = db_session.execute(query).scalars().all()
    else:
        pessoas = tabela_pessoas.select_todos_pessoas()

    # Busca apenas os logs do módulo 'Pessoa'
    logs_pessoas = db_session.execute(
        select(HistoricoLog)
        .where(HistoricoLog.modulo == "Pessoa")
        .order_by(HistoricoLog.data_hora.desc())
        .limit(30)
    ).scalars().all()

    return render_template("pessoas.html", pessoas=pessoas, logs=logs_pessoas)


@app.route("/pessoas/alterar-papel/<int:pessoa_id>", methods=["POST"])
@login_required
@roles_required("administrador")
def alterar_papel_pessoa(pessoa_id):
    pessoa = db_session.get(Pessoa, pessoa_id)

    if not pessoa:
        flash("Usuário não encontrado.", "error")
        return redirect(url_for("listar_pessoas"))

    novo_papel = request.form.get("papel", "").strip()
    papeis_validos = ["usuario", "tecnico", "administrador"]

    if novo_papel not in papeis_validos:
        flash("Nível de acesso inválido.", "error")
        return redirect(url_for("listar_pessoas"))

    # Trava de segurança: impede o admin de remover o próprio acesso de administrador
    if pessoa.id == current_user.id and novo_papel != "administrador":
        flash("Você não pode remover seu próprio nível de administrador.", "error")
        return redirect(url_for("listar_pessoas"))

    papel_antigo = pessoa.papel
    if papel_antigo != novo_papel:
        pessoa.papel = novo_papel
        db_session.commit()

        registrar_log(
            acao="Editou Permissão",
            detalhes=f"Usuário #{pessoa.id} ({pessoa.nome}) — Papel: '{papel_antigo}' → '{novo_papel}'",
            modulo="Pessoa"
        )
        flash(f"Nível de {pessoa.nome} alterado para {novo_papel} com sucesso!", "success")

    return redirect(url_for("listar_pessoas"))



@app.route("/usuarios/novo", methods=["GET", "POST"])
@login_required
@roles_required("administrador")
def novo_usuario():
    if request.method == "POST":
        nome = request.form.get("nome")
        telefone = request.form.get("telefone")
        email = request.form.get("email")
        data_nascimento = request.form.get("data_nascimento")

        if not nome:
            flash("Preencha o nome do usuário", "error")
            return render_template("usuarios.html")
        if not telefone:
            flash("Preencha o número de telefone", "error")
            return render_template("usuarios.html")
        if not email:
            flash("Preencha o email", "error")
            return render_template("usuarios.html")
        if not data_nascimento:
            flash("Preencha a data", "error")
            return render_template("usuarios.html")

        tabela_usuario.salvar(nome=nome, telefone=telefone, email=email, data_nascimento=data_nascimento)

        # Registra a criação no histórico
        registrar_log(
            acao="Criou Usuário",
            detalhes=f"Cadastrou o usuário '{nome}' (E-mail: {email}).",
            modulo="Usuario"
        )
        return redirect(url_for("listar_usuarios"))

    usuarios = tabela_usuario.select_todos()
    return render_template("usuarios.html", usuarios=usuarios)


@app.route("/usuarios/<id_usuario>", methods=["GET", "POST"])
@login_required
@roles_required("administrador")
def editar_usuario(id_usuario):
    usuario = tabela_usuario.select_um(id_usuario)

    if request.method == "POST":
        nome = request.form.get("nome")
        telefone = request.form.get("telefone")
        email = request.form.get("email")
        data_nascimento = request.form.get("data_nascimento")

        if not nome:
            flash("Preencha o nome do usuário", "error")
        elif not telefone:
            flash("Preencha o número de telefone", "error")
        elif not email:
            flash("Preencha o email", "error")
        elif not data_nascimento:
            flash("Preencha a data", "error")
        else:
            # 1. Detecta o que foi mudado antes de atualizar
            novos_dados = {
                "nome": nome,
                "telefone": telefone,
                "email": email,
                "data_nascimento": data_nascimento
            }
            o_que_mudou = detectar_mudancas_usuario(usuario, novos_dados)

            # 2. Atualiza no banco
            usuario.nome = nome
            usuario.telefone = telefone
            usuario.email = email
            usuario.data_nascimento = data_nascimento
            db_session.commit()

            # 3. Grava no histórico se houve alteração
            if o_que_mudou != "Nenhum campo alterado":
                registrar_log(
                    acao="Editou Usuário",
                    detalhes=f"Usuário #{usuario.id} ({usuario.nome}) — {o_que_mudou}",
                    modulo="Usuario"
                )

            flash("Usuário alterado com sucesso", category="success")

        return redirect(url_for("listar_usuarios"))

    usuarios = tabela_usuario.select_todos()
    return render_template("usuarios.html", usuarios=usuarios, editar=usuario)


@app.route("/usuarios/excluir/<usuario_id>", methods=["GET", "POST"])
@login_required
@roles_required("administrador")
def excluir_usuario(usuario_id):
    usuario_sql = select(Usuario).where(Usuario.id == usuario_id)
    usuario = db_session.execute(usuario_sql).scalar_one_or_none()
    if usuario:
        id_excluido = usuario.id
        nome_excluido = usuario.nome

        db_session.delete(usuario)
        db_session.commit()

        registrar_log(
            acao="Excluiu Usuário",
            detalhes=f"Excluiu o usuário #{id_excluido} ('{nome_excluido}').",
            modulo="Usuario"
        )
        flash("Usuário excluído com sucesso", category="success")
    return redirect(url_for("listar_usuarios"))


@app.route("/usuarios/detalhes/<id_usuario>")
@login_required
def detalhes_usuario(id_usuario):
    usuario = tabela_usuario.select_um(id_usuario)
    if not usuario:
        flash("Usuário não encontrado", "error")
        return redirect(url_for("listar_usuarios"))
    return render_template("detalhes_usuario.html", usuario=usuario)



# --- SERVIÇOS ---
@app.route("/servicos")
@login_required
def listar_servicos():
    termo_busca = request.args.get("busca", "").strip()

    if termo_busca:
        query = select(Servico).where(
            or_(
                Servico.nome.ilike(f"%{termo_busca}%"),
                Servico.status_servico.ilike(f"%{termo_busca}%"),
                Servico.prioridade.ilike(f"%{termo_busca}%"),
                Servico.equipamento.ilike(f"%{termo_busca}%"),
                Servico.recurso.ilike(f"%{termo_busca}%")
            )
        )
        servicos = db_session.execute(query).all()
    else:
        servicos = tabela_ordem_servico.select_todos()

    # Busca apenas os últimos 30 registros do módulo 'Servico'
    logs_servicos = db_session.execute(
        select(HistoricoLog)
        .where(HistoricoLog.modulo == "Servico")
        .order_by(HistoricoLog.data_hora.desc())
        .limit(30)
    ).scalars().all()

    return render_template("servico.html", servicos=servicos, logs=logs_servicos)




@app.route("/servicos/novo", methods=["GET", "POST"])
@login_required
def novo_servico(id_responsavel=None):
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        data_abertura = request.form.get("data_abertura")
        data_encerramento = request.form.get("data_encerramento")
        descricao = request.form.get("descricao")
        id_responsavel = request.form.get("id_responsavel")
        status_servico = request.form.get("status_servico")
        equipamento = request.form.get("equipamento")
        recurso = request.form.get("recurso")
        prioridade = request.form.get("prioridade")

        if not nome:
            flash("Preencha o nome", "error")
            return redirect(url_for("novo_servico"))

        # 1. Guarda o objeto retornado pela função salvar()
        servico_criado = tabela_ordem_servico.salvar(
            nome=nome,
            data_abertura=data_abertura,
            data_encerramento=data_encerramento,
            descricao=descricao,
            id_responsavel=id_responsavel,
            status_servico=status_servico,
            equipamento=equipamento,
            recurso=recurso,
            prioridade=prioridade
        )

        # 2. Só grava o log se o serviço foi realmente salvo sem erro no banco
        if servico_criado:
            registrar_log_servico(
                servico_id=servico_criado.id,
                acao="Criou OS",
                detalhes=f"Criou a OS #{servico_criado.id} ('{nome}') com status '{status_servico}' e prioridade '{prioridade}'."
            )

        return redirect(url_for("listar_servicos"))

    # Daqui para baixo é só quando a página é carregada (GET)
    servicos = tabela_ordem_servico.select_todos()
    equipamentos = db_session.execute(select(Equipamento)).scalars().all()
    recursos = db_session.execute(select(Recursos)).scalars().all()
    usuarios = db_session.execute(select(Usuario)).scalars().all()

    return render_template(
        "servico.html",
        servicos=servicos,
        lista_equipamentos=equipamentos,
        lista_recursos=recursos,
        lista_usuarios=usuarios,
    )



@app.route("/servicos/<id_servico>", methods=["GET", "POST"])
@login_required
@roles_required("administrador","tecnico")
def editar_servico(id_servico, id_responsavel=None):
    servico = tabela_ordem_servico.select_um(id_servico)

    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        data_abertura = request.form.get("data_abertura")
        data_encerramento = request.form.get("data_encerramento")
        descricao = request.form.get("descricao")
        id_responsavel = request.form.get("id_responsavel")
        status_servico = request.form.get("status_servico")
        equipamento = request.form.get("equipamento")
        recurso = request.form.get("recurso")
        prioridade = request.form.get("prioridade")

        if not nome:
            flash("Preencha o nome", "error")
            return redirect(url_for("editar_servico", id_servico=id_servico))

        # --- ENTRA AQUI O BLOCO 1 ---
        novos_dados = {
            "nome": nome,
            "id_responsavel": id_responsavel,
            "status_servico": status_servico,
            "prioridade": prioridade,
            "equipamento": equipamento if equipamento else "Nenhum",
            "recurso": recurso if recurso else "Nenhum",
            "descricao": descricao
        }
        o_que_mudou = detectar_mudancas_os(servico, novos_dados)
        # --------------------------------------------------------------------

        # --- AQUI FICA O BLOCO 2  ---
        servico.nome = nome
        servico.id_responsavel = id_responsavel
        servico.status_servico = status_servico
        servico.equipamento = equipamento if equipamento else "Nenhum"
        servico.recurso = recurso if recurso else "Nenhum"
        servico.prioridade = prioridade
        servico.descricao = descricao

        if data_abertura:
            servico.data_abertura = datetime.strptime(data_abertura, "%Y-%m-%dT%H:%M")
        if data_encerramento:
            servico.data_encerramento = datetime.strptime(data_encerramento, "%Y-%m-%dT%H:%M")

        db_session.commit()
        # --------------------------------------------------------------

        # --- ENTRA AQUI O BLOCO 3 ---
        registrar_log_servico(
            servico_id=servico.id,
            acao="Editou OS",
            detalhes=o_que_mudou
        )
        # ----------------------------------------------------

        flash("Serviço alterado com sucesso", category="success")
        return redirect(url_for("listar_servicos"))

    servicos = tabela_ordem_servico.select_todos()
    equipamentos = db_session.execute(select(Equipamento)).scalars().all()
    recursos = db_session.execute(select(Recursos)).scalars().all()
    usuarios = db_session.execute(select(Usuario)).scalars().all()

    return render_template(
        "servico.html",
        servicos=servicos,
        editar=servico,
        lista_equipamentos=equipamentos,
        lista_recursos=recursos,
        lista_usuarios=usuarios,
    )



@app.route("/servicos/excluir/<servico_id>", methods=["GET", "POST"])
@login_required
@roles_required("administrador", "tecnico")
def excluir_servico(servico_id):
    servico = tabela_ordem_servico.select_um(servico_id)
    if servico:
        id_excluido = servico.id
        nome_excluido = servico.nome

        db_session.delete(servico)
        db_session.commit()

        registrar_log(
            acao="Excluiu OS",
            detalhes=f"Excluiu a OS #{id_excluido} ('{nome_excluido}').",
            modulo="Servico"
        )
        flash("Serviço excluído com sucesso", category="success")
    return redirect(url_for("listar_servicos"))


@app.route("/servicos/detalhes/<id_servico>")
@login_required
def detalhes_servico(id_servico):
    servico = tabela_ordem_servico.select_um(id_servico)
    if not servico:
        flash("Serviço não encontrado", "error")
        return redirect(url_for("listar_servicos"))
    return render_template("detalhes_servico.html", servico=servico)

# --- EQUIPAMENTOS ---
# --- EQUIPAMENTOS ---
@app.route("/equipamentos")
@login_required
@roles_required("administrador", "tecnico")
def listar_equipamentos():
    termo_busca = request.args.get("busca", "").strip()
    ...

    if termo_busca:
        query = select(Equipamento).where(
            or_(
                Equipamento.nome.ilike(f"%{termo_busca}%"),
                Equipamento.tipo.ilike(f"%{termo_busca}%")
            )
        )
        equipamentos = db_session.execute(query).all()
    else:
        equipamentos = tabela_equipamento.select_todos_equipamentos()

    # Busca apenas os logs do módulo 'Equipamento'
    logs_equipamentos = db_session.execute(
        select(HistoricoLog)
        .where(HistoricoLog.modulo == "Equipamento")
        .order_by(HistoricoLog.data_hora.desc())
        .limit(30)
    ).scalars().all()

    return render_template("equipamentos.html", equipamentos=equipamentos, logs=logs_equipamentos)


@app.route("/equipamentos/novo", methods=["GET", "POST"])
@login_required
@roles_required("administrador", "tecnico")
def novo_equipamento():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        tipo = request.form.get("tipo", "").strip()

        if not nome:
            flash("Preencha o nome do equipamento", "error")
            return redirect(url_for("novo_equipamento"))

        equip_criado = tabela_equipamento.salvar_equipamento(nome=nome, tipo=tipo)

        # Registra a criação no histórico
        if equip_criado:
            registrar_log(
                acao="Criou Equipamento",
                detalhes=f"Cadastrou o equipamento #{equip_criado.id} '{nome}' (Tipo: {tipo}).",
                modulo="Equipamento"
            )

        return redirect(url_for("listar_equipamentos"))

    equipamentos = tabela_equipamento.select_todos_equipamentos()
    return render_template("equipamentos.html", equipamentos=equipamentos)


@app.route("/equipamentos/<id_equipamento>", methods=["GET", "POST"])
@login_required
@roles_required("administrador", "tecnico")
def editar_equipamento(id_equipamento):
    equipamento = tabela_equipamento.select_um(id_equipamento)

    if request.method == "POST":
        nome_novo = request.form.get("nome", "").strip()
        tipo_novo = request.form.get("tipo", "").strip()

        # 1. Detecta o que foi mudado antes de atualizar
        novos_dados = {
            "nome": nome_novo,
            "tipo": tipo_novo
        }
        o_que_mudou = detectar_mudancas_equipamento(equipamento, novos_dados)

        # 2. Atualiza no banco
        equipamento.nome = nome_novo
        equipamento.tipo = tipo_novo
        db_session.commit()

        # 3. Grava no histórico se houve alteração
        if o_que_mudou != "Nenhum campo alterado":
            registrar_log(
                acao="Editou Equipamento",
                detalhes=f"Equipamento #{equipamento.id} ({equipamento.nome}) — {o_que_mudou}",
                modulo="Equipamento"
            )

        flash("Equipamento alterado com sucesso", category="success")
        return redirect(url_for("listar_equipamentos"))

    equipamentos = tabela_equipamento.select_todos_equipamentos()
    return render_template("equipamentos.html", equipamentos=equipamentos, editar=equipamento)



@app.route("/equipamentos/excluir/<equipamento_id>", methods=["GET", "POST"])
@login_required
@roles_required("administrador", "tecnico")
def excluir_equipamento(equipamento_id):
    equipamento = tabela_equipamento.select_um(equipamento_id)
    if equipamento:
        id_excluido = equipamento.id
        nome_excluido = equipamento.nome

        db_session.delete(equipamento)
        db_session.commit()

        registrar_log(
            acao="Excluiu Equipamento",
            detalhes=f"Excluiu o equipamento #{id_excluido} ('{nome_excluido}').",
            modulo="Equipamento"
        )
        flash("Equipamento excluído com sucesso", category="success")
    return redirect(url_for("listar_equipamentos"))


@app.route("/equipamentos/detalhes/<id_equipamento>")
@login_required
@roles_required("administrador", "tecnico")
def detalhes_equipamento(id_equipamento):
    equipamento = tabela_equipamento.select_um(id_equipamento)
    ...
    equipamento = tabela_equipamento.select_um(id_equipamento)
    if not equipamento:
        flash("Equipamento não encontrado", "error")
        return redirect(url_for("listar_equipamentos"))
    return render_template("detalhes_equipamentos.html", equipamento=equipamento)



# --- RECURSOS ---
# --- RECURSOS ---
@app.route("/recursos")
@login_required
@roles_required("administrador", "tecnico")
def listar_recursos():
    termo_busca = request.args.get("busca", "").strip()
    ...


    query = select(Recursos)
    if termo_busca:
        query = query.where(Recursos.nome.ilike(f"%{termo_busca}%"))

    recursos = db_session.execute(query).all()

    # Busca apenas os logs do módulo 'Recurso'
    logs_recursos = db_session.execute(
        select(HistoricoLog)
        .where(HistoricoLog.modulo == "Recurso")
        .order_by(HistoricoLog.data_hora.desc())
        .limit(30)
    ).scalars().all()

    return render_template("recursos.html", recursos=recursos, logs=logs_recursos)


@app.route("/recursos/novo", methods=["GET", "POST"])
@login_required
@roles_required("administrador", "tecnico")
def novo_recurso():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()

        if not nome:
            flash("Preencha o nome do recurso", "error")
            return redirect(url_for("novo_recurso"))

        novo = Recursos(nome=nome)
        db_session.add(novo)
        db_session.commit()

        # Registra a criação no histórico
        registrar_log(
            acao="Criou Recurso",
            detalhes=f"Cadastrou o recurso #{novo.id} '{nome}'.",
            modulo="Recurso"
        )

        flash("Recurso cadastrado com sucesso", category="success")
        return redirect(url_for("listar_recursos"))

    recursos = db_session.execute(select(Recursos)).all()
    return render_template("recursos.html", recursos=recursos)


@app.route("/recursos/<recurso_id>", methods=["GET", "POST"])
@login_required
@roles_required("administrador", "tecnico")
def editar_recurso(recurso_id):
    recurso = db_session.execute(select(Recursos).where(Recursos.id == recurso_id)).scalar_one_or_none()

    if request.method == "POST":
        nome_antigo = str(recurso.nome or "Vazio").strip()
        nome_novo = request.form.get("nome", "").strip()

        recurso.nome = nome_novo
        db_session.commit()

        # Grava no histórico se o nome realmente mudou
        if nome_antigo != nome_novo:
            registrar_log(
                acao="Editou Recurso",
                detalhes=f"Recurso #{recurso.id} — Nome: '{nome_antigo}' → '{nome_novo}'",
                modulo="Recurso"
            )

        flash("Recurso alterado com sucesso", category="success")
        return redirect(url_for("listar_recursos"))

    recursos = db_session.execute(select(Recursos)).all()
    return render_template("recursos.html", recursos=recursos, editar=recurso)



@app.route("/recursos/excluir/<recurso_id>", methods=["GET", "POST"])
@login_required
@roles_required("administrador", "tecnico")
def excluir_recurso(recurso_id):
    recurso = db_session.execute(select(Recursos).where(Recursos.id == recurso_id)).scalar_one_or_none()
    if recurso:
        id_excluido = recurso.id
        nome_excluido = recurso.nome

        db_session.delete(recurso)
        db_session.commit()

        registrar_log(
            acao="Excluiu Recurso",
            detalhes=f"Excluiu o recurso #{id_excluido} ('{nome_excluido}').",
            modulo="Recurso"
        )
        flash("Recurso excluído com sucesso", category="success")
    return redirect(url_for("listar_recursos"))


@app.route("/recursos/detalhes/<recurso_id>")
@login_required
@roles_required("administrador", "tecnico")
def detalhes_recurso(recurso_id):
    recurso = db_session.execute(select(Recursos).where(Recursos.id == recurso_id)).scalar_one_or_none()
    ...

    recurso = db_session.execute(select(Recursos).where(Recursos.id == recurso_id)).scalar_one_or_none()
    if not recurso:
        flash("Recurso não encontrado", "error")
        return redirect(url_for("listar_recursos"))
    return render_template("detalhes_recurso.html", recurso=recurso)


# 1. Função usada nas rotas de SERVIÇOS (mantida para não quebrar o que você já fez)
def registrar_log_servico(servico_id, acao, detalhes):
    try:
        nome_usuario = current_user.nome if current_user.is_authenticated else "Sistema"
        novo_log = HistoricoLog(
            servico_id=servico_id,
            modulo="Servico",
            usuario_nome=nome_usuario,
            acao=acao,
            detalhes=detalhes
        )
        db_session.add(novo_log)
        db_session.commit()
    except Exception as e:
        db_session.rollback()
        print(f"Erro ao gravar log: {e}")


# 2. Função usada nas rotas de USUÁRIOS (e futuros módulos)
def registrar_log(acao, detalhes, modulo="Usuario", servico_id=None):
    try:
        nome_usuario = current_user.nome if current_user.is_authenticated else "Sistema"
        novo_log = HistoricoLog(
            servico_id=servico_id,
            modulo=modulo,
            usuario_nome=nome_usuario,
            acao=acao,
            detalhes=detalhes
        )
        db_session.add(novo_log)
        db_session.commit()
    except Exception as e:
        db_session.rollback()
        print(f"Erro ao gravar log: {e}")


# 3. Mantém a detectar_mudancas_os(...) que você já tem e adiciona esta para usuários:
def detectar_mudancas_usuario(user_antigo, novos_dados):
    mudancas = []
    campos = {
        "nome": "Nome",
        "telefone": "Telefone",
        "email": "E-mail",
        "data_nascimento": "Data de Nascimento"
    }

    for campo, label in campos.items():
        val_antigo = getattr(user_antigo, campo)
        val_novo = novos_dados.get(campo)

        if hasattr(val_antigo, "strftime"):
            val_antigo = val_antigo.strftime("%Y-%m-%d")

        str_antigo = str(val_antigo or "Vazio").strip()
        str_novo = str(val_novo or "Vazio").strip()

        if str_antigo != str_novo:
            mudancas.append(f"{label}: '{str_antigo}' → '{str_novo}'")

    return " | ".join(mudancas) if mudancas else "Nenhum campo alterado"
def detectar_mudancas_os(os_antiga, novos_dados):
    mudancas = []
    campos = {
        "nome": "Mandante",
        "id_responsavel": "Responsável",
        "status_servico": "Status",
        "prioridade": "Prioridade",
        "equipamento": "Equipamento",
        "recurso": "Recurso",
        "descricao": "Descrição"
    }

    for campo, label in campos.items():
        val_antigo = getattr(os_antiga, campo)
        val_novo = novos_dados.get(campo)

        str_antigo = str(val_antigo or "Vazio").strip()
        str_novo = str(val_novo or "Vazio").strip()

        if str_antigo != str_novo:
            mudancas.append(f"{label}: '{str_antigo}' → '{str_novo}'")

    return " | ".join(mudancas) if mudancas else "Nenhum campo alterado"

def detectar_mudancas_equipamento(equip_antigo, novos_dados):
    mudancas = []
    campos = {
        "nome": "Nome",
        "tipo": "Tipo"
    }

    for campo, label in campos.items():
        str_antigo = str(getattr(equip_antigo, campo) or "Vazio").strip()
        str_novo = str(novos_dados.get(campo) or "Vazio").strip()

        if str_antigo != str_novo:
            mudancas.append(f"{label}: '{str_antigo}' → '{str_novo}'")

    return " | ".join(mudancas) if mudancas else "Nenhum campo alterado"
@app.route("/usuarios")
@login_required
@roles_required("administrador")
def listar_usuarios():
    db_session.commit()
    termo_busca = request.args.get("busca", "").strip()

    query = select(Usuario, Servico).outerjoin(Servico, Usuario.servico_id == Servico.id)
    if termo_busca:
        query = query.where(
            or_(
                Usuario.nome.ilike(f"%{termo_busca}%"),
                Usuario.email.ilike(f"%{termo_busca}%"),
                Usuario.telefone.ilike(f"%{termo_busca}%")
            )
        )

    usuarios_do_banco = db_session.execute(query).all()
    todos_servicos = db_session.execute(select(Servico)).scalars().all()

    logs_usuarios = db_session.execute(
        select(HistoricoLog)
        .where(HistoricoLog.modulo == "Usuario")
        .order_by(HistoricoLog.data_hora.desc())
        .limit(30)
    ).scalars().all()

    return render_template(
        "usuarios.html",
        usuarios=usuarios_do_banco,
        servicos=todos_servicos,
        logs=logs_usuarios
    )




if __name__ == "__main__":
    app.run(debug=True)
