import logging, os, aiofiles
from fastapi import APIRouter, Depends, UploadFile, status
from fastapi.responses import JSONResponse
from core.config import get_settings, Settings
from .schemes.data import ProcessRequest
from repositories.db_schemes import DataChunk, Asset
from repositories.enums.AssetTypeEnum import AssetTypeEnum

from repositories import (
    ResponseSignal, 
    AssetRepository, 
    ProjectRepository,
    ChunkRepository)

from controllers import (
    DataController, 
    ProcessController,
    NLPController)

from core.dependencies import (
    get_project_repository, 
    get_asset_repository, 
    get_chunk_repository, 
    get_process_controller, 
    get_data_controller,
    get_nlp_controller)


logger = logging.getLogger('uvicorn.error')

data_router = APIRouter(
    prefix="/api/v1/data",
    tags=["api_v1", "data"],
)

@data_router.post("/upload/{project_id}")
async def upload_data(project_id: int, 
                      file: UploadFile, 
                      project_repository: ProjectRepository = Depends(get_project_repository),
                      asset_repository: AssetRepository = Depends(get_asset_repository),
                      data_controller: DataController = Depends(get_data_controller),
                      app_settings: Settings = Depends(get_settings)):


    project = await project_repository.get_project_or_create_one(
        project_id=project_id
    )

    #Validate file
    is_valid, result_signal = data_controller.check_upload(file=file)

    if not is_valid:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": result_signal
            }
        )

    file_path, file_id = data_controller.generate_unique_file_path(
        original_file_name=file.filename,
        project_id=project_id
    )

    try:
        async with aiofiles.open(file_path, 'wb') as out_file:
            while chunk := await file.read(app_settings.FILE_DEFAULT_CHUNK_SIZE):
                await out_file.write(chunk)
    except Exception as e:

        logger.error(f"Error while uploading file: {e}")

        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": ResponseSignal.FILE_UPLOAD_FAILED.value
            }
        )

    asset_resource = Asset(
        asset_project_id=project.project_id,
        asset_type=AssetTypeEnum.FILE.value,
        asset_name=file_id,
        asset_size=os.path.getsize(file_path)
    )

    try:

        asset_record = await asset_repository.create_asset(
            asset=asset_resource
            )
        
    except Exception as e:
        logger.error(f"Error while saving asset in DB: {e}")
        if os.path.exists(file_path):
            os.remove(file_path)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"signal": ResponseSignal.FILE_UPLOAD_FAILED.value}
        )
    
    return JSONResponse(
        content={
            "signal": ResponseSignal.FILE_UPLOAD_SUCCESS.value,
            "file_id": str(asset_record.asset_id)
        }
    )

@data_router.post("/process/{project_id}")
async def process_endpoint(project_id: int, 
                           process_request: ProcessRequest,
                           project_repository: ProjectRepository = Depends(get_project_repository),
                           asset_repository: AssetRepository = Depends(get_asset_repository),
                           chunk_repository: ChunkRepository = Depends(get_chunk_repository),
                           process_controller: ProcessController = Depends(get_process_controller),
                           nlp_controller: NLPController = Depends(get_nlp_controller)):

    chunk_size = process_request.chunk_size
    overlap_size = process_request.overlap_size
    do_reset = process_request.do_reset

    project = await project_repository.get_project_or_create_one(
        project_id=project_id
    )


    project_files_ids = {}
    if process_request.file_id:
        asset_record = await asset_repository.get_asset_record(
            asset_project_id=project.project_id,
            asset_name=process_request.file_id,
        )

        if asset_record is None:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "signal": ResponseSignal.FILE_ID_ERROR.value,
                }
            )
        
        project_files_ids = {
            asset_record.asset_id: asset_record.asset_name
        }
    else:        

        project_files = await asset_repository.get_all_project_assets(
            asset_project_id=project.project_id,
            asset_type=AssetTypeEnum.FILE.value,
        )

        project_files_ids = {
            record.asset_project_id: record.asset_name
            for record in project_files
        }

    if len(project_files_ids) == 0:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": ResponseSignal.NO_FILES_ERROR.value,
            }
        )
    
    if do_reset == 1:
        collection_name = nlp_controller.create_collection_name(project_id=project.project_id)
        _= await nlp_controller.vectordb_client.delete_collection(collection_name=collection_name)

        _= await chunk_repository.delete_chunks_by_project_id(
            project_id=project.project_id
        )

    no_records = 0
    no_files = 0

    for asset_id, file_id in project_files_ids.items():
        file_content = process_controller.get_file_content(project_id=project_id, file_id=file_id)

        if file_content is None:
            logger.error(f"Error while processing file: {file_id}")
            continue

        file_chunks = process_controller.process_file_content(
            file_content=file_content,
            chunk_size=chunk_size,
            overlap_size=overlap_size
        )

        if file_chunks is None or len(file_chunks) == 0:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "signal": ResponseSignal.PROCESSING_FAILED.value
                }
            )

        file_chunks_records = [
            DataChunk(
                chunk_text=chunk.page_content,
                chunk_metadata=chunk.metadata,
                chunk_order=i+1,
                chunk_project_id=project.project_id,
                chunk_asset_id=asset_id
            )
            for i, chunk in enumerate(file_chunks)
        ]

        no_records += await chunk_repository.insert_many_chunks(chunks=file_chunks_records)
        no_files +=1

    return JSONResponse(
        content={
            "signal": ResponseSignal.PROCESSING_SUCCESS.value,
            "inserted_chunks": no_records,
            "processed_files": no_files,
        }
    )
