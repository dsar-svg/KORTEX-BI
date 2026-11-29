import argparse
import asyncio
from getpass import getpass

from pydantic import TypeAdapter, ValidationError
from sqlalchemy.dialects.postgresql import insert

from app.core.db import Session, engine
from app.core.security import passwords
from app.models import Role, User
from app.schemas.accounts import Email, Name


async def create_superadmin(email: str, name: str, password: str) -> bool:
    try:
        async with Session.begin() as db:
            result = await db.execute(
                insert(User)
                .values(email=email, full_name=name, hashed_password=passwords.hash(password), role=Role.SUPERADMIN)
                .on_conflict_do_nothing(index_elements=[User.email])
                .returning(User.id)
            )
            return result.scalar_one_or_none() is not None
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Crea una cuenta SuperAdmin de KÓRTEX.")
    parser.add_argument("email", help="Correo de la cuenta")
    parser.add_argument("--name", default="Soporte KÓRTEX", help="Nombre visible")
    args = parser.parse_args()
    try:
        email = TypeAdapter(Email).validate_python(args.email)
        name = TypeAdapter(Name).validate_python(args.name)
    except ValidationError:
        parser.error("Introduce un correo y un nombre válidos.")
    password = getpass("Contraseña (16 a 256 caracteres): ")
    if not 16 <= len(password) <= 256:
        parser.error("La contraseña debe tener entre 16 y 256 caracteres.")
    if password != getpass("Confirma la contraseña: "):
        parser.error("Las contraseñas no coinciden.")
    if not asyncio.run(create_superadmin(email, name, password)):
        parser.error("El correo ya está registrado.")
    print("Cuenta SuperAdmin creada.")


if __name__ == "__main__":
    main()
