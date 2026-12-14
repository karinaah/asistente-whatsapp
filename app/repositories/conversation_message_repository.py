from sqlalchemy.orm import Session

from app.models.conversation_message_db import ConversationMessageDB


class ConversationMessageRepository:

    def add(
        self,
        db: Session,
        session_id: str,
        role: str,
        content: str,
        user_id: int | None = None,
    ) -> ConversationMessageDB:
        message = ConversationMessageDB(
            session_id=session_id,
            user_id=user_id,
            role=role,
            content=content,
        )

        db.add(message)
        db.commit()
        db.refresh(message)

        return message

    def get_by_session(
        self,
        db: Session,
        session_id: str,
        user_id: int | None = None,
    ) -> list[ConversationMessageDB]:
        query = (
            db.query(ConversationMessageDB)
            .filter(
                ConversationMessageDB.session_id
                == session_id
            )
        )

        query = query.filter(
            ConversationMessageDB.user_id == user_id
        )

        return (
            query
            .order_by(
                ConversationMessageDB.created_at.asc(),
                ConversationMessageDB.id.asc(),
            )
            .all()
        )

    def get_recent_by_session(
        self,
        db: Session,
        session_id: str,
        user_id: int | None = None,
        limit: int = 10,
    ) -> list[ConversationMessageDB]:

        if not 1 <= limit <= 50:
            raise ValueError(
                "El límite de mensajes debe estar entre 1 y 50."
            )

        messages = (
            db.query(ConversationMessageDB)
            .filter(
                ConversationMessageDB.session_id == session_id,
                ConversationMessageDB.user_id == user_id,
            )
            .order_by(
                ConversationMessageDB.created_at.desc(),
                ConversationMessageDB.id.desc(),
            )
            .limit(limit)
            .all()
        )

        return list(reversed(messages))

    def add_exchange(
        self,
        db: Session,
        session_id: str,
        user_id: int,
        user_content: str,
        assistant_content: str,
    ) -> None:

        if user_id is None or user_id <= 0:
            raise ValueError(
                "Se requiere un usuario válido."
            )

        if not session_id or not session_id.strip():
            raise ValueError(
                "Se requiere una sesión válida."
            )

        user_message = ConversationMessageDB(
            session_id=session_id,
            user_id=user_id,
            role="user",
            content=user_content,
        )

        assistant_message = ConversationMessageDB(
            session_id=session_id,
            user_id=user_id,
            role="assistant",
            content=assistant_content,
        )

        try:
            db.add_all([
                user_message,
                assistant_message,
            ])

            db.commit()

        except Exception:
            db.rollback()
            raise