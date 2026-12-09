from mcadmin.models.sessions import Sessions


class SessionsService:
    def __init__(self):
        pass

    async def get_user_sessions(self, user_id: int) -> list[Sessions] | None:
        sessions = await Sessions.filter(user_id=user_id).order_by("-created_at")

        return sessions

    async def delete_user_session(self, user_id: int, session_id: int) -> None:
        await Sessions.filter(user_id=user_id, id=session_id).delete()

    async def session_exists(self, token: str) -> bool:
        return await Sessions.exists(token=token)

    async def delete_session(self, token: str) -> None:
        await Sessions.filter(token=token).delete()

    async def delete_all_user_sessions(self, user_id: int, *, except_token: str | None = None) -> None:
        query = Sessions.filter(user_id=user_id)

        if except_token:
            query = query.exclude(token=except_token)

        await query.delete()
        
    async def get_user_session(self, user_id: int, session_id: int) -> Sessions | None:
        return await Sessions.get_or_none(user_id=user_id, id=session_id)