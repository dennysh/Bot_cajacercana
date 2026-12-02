"""Roles y permisos."""

from src.bot.settings import BotSettings


def _con_roles(monkeypatch, admin="1", tecnico="2,3"):
    monkeypatch.setenv("ADMIN_USERS", admin)
    monkeypatch.setenv("TECNICO_USERS", tecnico)
    monkeypatch.setenv("ALLOWED_USERS", "")
    return BotSettings()


def test_roles_admin_tecnico_y_sin_acceso(monkeypatch):
    s = _con_roles(monkeypatch)
    assert s.get_rol("1") == "admin"
    assert s.get_rol("2") == "tecnico" and s.get_rol(3) == "tecnico"
    assert s.get_rol("99") is None


def test_solo_usuarios_con_rol_estan_permitidos(monkeypatch):
    s = _con_roles(monkeypatch)
    assert s.is_user_allowed("1") and s.is_user_allowed("2")
    assert not s.is_user_allowed("99")


def test_sin_roles_configurados_nadie_entra(monkeypatch):
    s = _con_roles(monkeypatch, admin="", tecnico="")
    assert not s.is_user_allowed("1")

