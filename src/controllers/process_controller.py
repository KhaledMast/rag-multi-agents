import os
from .project_controller import ProjectController
from langchain_community.document_loaders import TextLoader
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from repositories import ProcessingEnum
from typing import List
from dataclasses import dataclass

@dataclass
class Document:
    page_content: str
    metadata: dict

class ProcessController:

    def __init__(self, project_controller: ProjectController):

        self.project = project_controller

    def get_file_extension(self, file_id: str) -> str:
        return os.path.splitext(file_id)[-1].lower()

    def get_file_loader(self, project_id: int, file_id: str):

        file_extension = self.get_file_extension(file_id=file_id)
        project_path = self.project.get_project_path(project_id=project_id)
        file_path = os.path.join(
            project_path, 
            file_id
        )

        if not os.path.exists(file_path):
            return None

        if file_extension == ProcessingEnum.TXT.value:
            return TextLoader(file_path, encoding='utf-8')
        
        if file_extension == ProcessingEnum.PDF.value:
            return PyPDFLoader(file_path)

        return None

    def get_file_content(self, project_id: int,  file_id: str):

        loader = self.get_file_loader(project_id=project_id, file_id=file_id)

        if loader is None:
            return None

        documents = loader.load()
        return documents

    def process_file_content(self, file_content: list,
                             chunk_size: int = 100, overlap_size: int = 20):

        overlap_size = max(0, min(overlap_size, chunk_size - 1))

        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=overlap_size,
            length_function=len
        )

        file_content_texts = [
            doc.page_content 
            for doc in file_content
        ]

        file_content_metadatas= [
            doc.metadata 
            for doc in file_content
        ]

        chunks = text_splitter.create_documents(
            texts=file_content_texts,
            metadatas=file_content_metadatas
        )

        # chunks = self.process_simpler_splitter(
        #     texts=file_content_texts,
        #     metadatas=file_content_metadatas,
        #     chunk_size=chunk_size,
        # )

        return chunks

    def process_simpler_splitter(self, texts: List[str], metadatas: List[dict], chunk_size: int, splitter_tag: str="\n"):
        
        full_text = " ".join(texts)


        lines = [ doc.strip() for doc in full_text.split(splitter_tag) if len(doc.strip()) > 1 ]

        chunks = []
        current_chunk = ""

        for line in lines:
            current_chunk += line + splitter_tag
            if len(current_chunk) >= chunk_size:
                chunks.append(Document(
                    page_content=current_chunk.strip(),
                    metadata={}
                ))

                current_chunk = ""

        if current_chunk.strip():
            chunks.append(Document(
                page_content=current_chunk.strip(),
                metadata={}
            ))

        return chunks