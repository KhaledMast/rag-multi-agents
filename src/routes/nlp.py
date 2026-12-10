import logging
from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from routes.schemes.nlp import PushRequest, SearchRequest
from repositories.project_repository import ProjectRepository
from controllers import NLPController
from repositories import ResponseSignal
from tasks.data_indexing import index_data_content

from core.dependencies import (
    get_project_repository,
    get_chunk_repository,
    get_nlp_controller)

logger = logging.getLogger('uvicorn.error')

nlp_router = APIRouter(
    prefix="/api/v1/nlp",
    tags=["api_v1", "nlp"],
)


@nlp_router.post("/index/push/{project_id}")
async def index_project(project_id: int, 
                        push_request: PushRequest,
                        project_repository: ProjectRepository = Depends(get_project_repository)):
    

    project = await project_repository.get_project(project_id=project_id)

    if not project:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"signal": ResponseSignal.PROJECT_NOT_FOUND_ERROR.value},
        )

    task = index_data_content.delay(
        project_id=project_id,
        do_reset=push_request.do_reset,
    )

    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "signal": ResponseSignal.DATA_PUSH_TASK_READY.value,
            "task_id": task.id,
        },
    )


@nlp_router.get("/index/info/{project_id}")
async def get_project_index_info(project_id: int,
                                 project_repository: ProjectRepository = Depends(get_project_repository),
                                 nlp_controller: NLPController = Depends(get_nlp_controller)):


    project = await project_repository.get_project(
        project_id=project_id
    )

    if not project:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": ResponseSignal.PROJECT_NOT_FOUND_ERROR.value
            }
        )


    collection_info = await nlp_controller.get_vector_db_collection_info(project=project)

    return JSONResponse(
        content={
            "signal": ResponseSignal.VECTORDB_COLLECTION_RETRIEVED.value,
            "collection_info": collection_info
        }
    )

@nlp_router.post("/index/search/{project_id}")
async def search_index(project_id: int, 
                       search_request: SearchRequest,
                       project_repository: ProjectRepository = Depends(get_project_repository),
                       nlp_controller: NLPController = Depends(get_nlp_controller)):
    

    project = await project_repository.get_project(
        project_id=project_id
    )

    if not project:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": ResponseSignal.PROJECT_NOT_FOUND_ERROR.value
            }
        )


    results = await nlp_controller.search_vector_db_collection(project=project, text=search_request.text, limit=search_request.limit)

    if not results:
        return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "signal": ResponseSignal.VECTORDB_SEARCH_ERROR.value
                }
            )
    
    return JSONResponse(
        content={
            "signal": ResponseSignal.VECTORDB_SEARCH_SUCCESS.value,
            "results": [result.model_dump() for result in results]
        }
    )

@nlp_router.post("/index/answer/{project_id}")
async def answer_rag(project_id: int, 
                     search_request: SearchRequest,
                     project_repository: ProjectRepository = Depends(get_project_repository),
                     nlp_controller: NLPController = Depends(get_nlp_controller)):
    
    
    project = await project_repository.get_project(
        project_id=project_id
    )

    if not project:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": ResponseSignal.PROJECT_NOT_FOUND_ERROR.value
            }
        )


    answer, full_prompt, chat_history = await nlp_controller.answer_rag_question(
        project=project,
        query=search_request.text,
        limit=search_request.limit,
    )

    if not answer:
        return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "signal": ResponseSignal.RAG_ANSWER_ERROR.value
                }
        )
    
    return JSONResponse(
        content={
            "signal": ResponseSignal.RAG_ANSWER_SUCCESS.value,
            "answer": answer,
            "full_prompt": full_prompt,
            "chat_history": chat_history
        }
    )