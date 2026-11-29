from app.adapters.base import ERPAdapter, Snapshot


class ProfitPlusAdapter(ERPAdapter):
    """Reserva el contrato de normalización para el futuro conector SQL Server."""

    def test_connection(self) -> None:
        raise NotImplementedError("El conector Profit Plus aún no está disponible.")

    def fetch_snapshot(self) -> Snapshot:
        raise NotImplementedError("El conector Profit Plus aún no está disponible.")
