from sqlalchemy.orm import Session

from app.models import DiagnosticSettings


def get_settings(db: Session) -> DiagnosticSettings:
    row = db.get(DiagnosticSettings, 1)
    if row is None:
        row = DiagnosticSettings(id=1)
        db.add(row)
        db.commit()
    return row
