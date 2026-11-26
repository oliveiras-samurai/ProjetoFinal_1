from models import Pessoa, db_session

def criar_usuario():
    tecnico=Pessoa(nome="vitortec",email="vitor.tec@gmail.com",papel="tecnico")
    tecnico.set_password("23")
    db_session.add(tecnico)
    db_session.commit()
    print('Usuário criado com sucesso!')

criar_usuario()