from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config.dependencies import get_db
from app.config.auth_dependencies import get_current_user
from app.models.user_db import UserDB
from app.models.assistant_chat import (
    AssistantChatRequest,
    AssistantChatResponse,
)
from app.services.conversation_workflow_service import (
    ConversationWorkflowService,
)


router = APIRouter(
    prefix="/assistant",
    tags=["Assistant"],
)

conversation_workflow_service = ConversationWorkflowService()


@router.post(
    "/chat",
    response_model=AssistantChatResponse,
)
def chat(
    request: AssistantChatRequest,
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
) -> AssistantChatResponse:

    authenticated_request = request.model_copy(
        update={
            "user_id": current_user.id,
        }
    )

    return conversation_workflow_service.chat(
        db=db,
        request=authenticated_request,
    )