import logging
from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from routes.schemes.nlp import PushRequest, SearchRequest
from repositories.project_repository import ProjectRepository
from repositories.chunk_repository import ChunkRepository
from controllers import NLPController
from repositories import ResponseSignal
from tqdm.auto import tqdm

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
                        project_repository: ProjectRepository = Depends(get_project_repository),
                        chunk_repository: ChunkRepository = Depends(get_chunk_repository),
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

    has_records = True
    page_no = 1
    inserted_items_count = 0
    idx = 0
    should_reset = bool(push_request.do_reset)

    collection_name = nlp_controller.create_collection_name(project_id=project.project_id)

    _= await nlp_controller.vectordb_client.create_collection(
        collection_name=collection_name,
        embedding_size=nlp_controller.embedding_client.embedding_size,
        do_reset=bool(push_request.do_reset)
    )

    total_chunks_count = await chunk_repository.get_total_chunks_count(project_id=project.project_id)
    bar = tqdm(total=total_chunks_count, desc="Vector Indexing", position=0)

    while has_records:
        page_chunks = await chunk_repository.get_project_chunks(project_id=project.project_id, page_no=page_no)
        if len(page_chunks):
            page_no += 1
        
        if not page_chunks or len(page_chunks) == 0:
            has_records = False
            break

        chunks_ids =  [ c.chunk_id for c in page_chunks ]
        idx += len(page_chunks)
        
        is_inserted = await nlp_controller.index_into_vector_db(
            project=project,
            chunks=page_chunks,
            chunks_ids=chunks_ids
        )

        should_reset = False

        if not is_inserted:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "signal": ResponseSignal.INSERT_INTO_VECTORDB_ERROR.value
                }
            )

        bar.update(len(page_chunks))
        inserted_items_count += len(page_chunks)
        
    return JSONResponse(
        content={
            "signal": ResponseSignal.INSERT_INTO_VECTORDB_SUCCESS.value,
            "inserted_items_count": inserted_items_count
        }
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