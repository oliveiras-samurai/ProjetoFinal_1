from sqlalchemy import select

from models import Pessoa, db_session

def select_todos_pessoas():
    pessoas_sql = select(Pessoa)
    pessoas = db_session.execute(pessoas_sql).scalars().all()
    return pessoas
def select_um(id):
    pessoa_sql = select(Pessoa).where(Pessoa.id == id)
    pessoa = db_session.execute(pessoa_sql).scalars().all()
    return pessoa