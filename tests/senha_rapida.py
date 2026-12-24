from apps.contas.senhas import Argon2id


class Argon2idRapido(Argon2id):
    time_cost = 1
    memory_cost = 1024
