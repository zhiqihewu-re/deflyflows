"""Run inside Gateway via docker compose exec -it, never pass passwords in argv."""
import asyncio, getpass, sys
from deerflow.config import get_app_config
from deerflow.persistence.engine import init_engine_from_config, close_engine
from app.gateway.deps import get_local_provider
from app.gateway.routers.auth import RegisterRequest

async def create(admin, secret, email, password):
    await init_engine_from_config(get_app_config().database)
    try:
        provider = get_local_provider()
        actor = await provider.authenticate(dict(email=admin,password=secret))
        if not actor or actor.system_role != "admin":
            raise SystemExit("Administrator authentication required")
        try:
            body = RegisterRequest(email=email,password=password)
            await provider.create_user(email=body.email,password=body.password,system_role="user")
        except ValueError:
            raise SystemExit("Invalid address, weak password or duplicate user") from None
        print("User created")
    finally:
        await close_engine()

if __name__ == "__main__":
    if not sys.stdin.isatty():
        raise SystemExit("Interactive terminal required")
    asyncio.run(create(input("Admin email: "),getpass.getpass("Admin password: "),
                       input("New email: "),getpass.getpass("New password: ")))
