from ..LLMInterface import LLMInterface
from ..LLMEnums import CoHereEnums, DocumentTypeEnum
import cohere, logging
from typing import List, Union


class CoHereProvider(LLMInterface):


    def __init__(self, api_key: str, 
                        default_input_max_characters: int=1000,
                        default_generation_max_output_tokens: int=1000,
                        default_generation_temperature: float=0.1):
            
        self.api_key = api_key
        
        self.default_input_max_characters = default_input_max_characters
        self.default_generation_max_output_tokens = default_generation_max_output_tokens
        self.default_generation_temperature = default_generation_temperature

        self.generation_model_id = None

        self.embedding_model_id = None
        self.embedding_size = None

        self.rerank_model_id = None

        # TODO Client --> ClientV2
        self.client = cohere.Client(api_key=self.api_key)

        self.enums = CoHereEnums
        self.logger = logging.getLogger(__name__)


    def set_generation_model(self, model_id: str):
        self.generation_model_id = model_id


    def set_embedding_model(self, model_id: str, embedding_size: int):
        self.embedding_model_id = model_id  
        self.embedding_size = embedding_size  


    def process_text(self, text: str, max_characters: int = None):
        max_characters = max_characters if max_characters is not None else self.default_input_max_characters
        if max_characters <= 0:
            return text.strip()
        return text[:max_characters].strip()
    

    def generate_text(self, prompt: str, chat_history: list=None, max_output_tokens: int=None,
                                temperature: float = None):

        if not self.client:
            self.logger.error("CoHere Client was not set")
            return None

        if not self.generation_model_id:
            self.logger.error("Generation model for CoHere was not set")
            return None

        max_output_tokens = max_output_tokens if max_output_tokens else self.default_generation_max_output_tokens
        temperature = temperature if temperature else self.default_generation_temperature
        history = list(chat_history) if chat_history else []

        response = self.client.chat(
            model=self.generation_model_id,
            chat_history=history,
            message=self.process_text(prompt),
            temperature=temperature,
            max_tokens=max_output_tokens
        )

        if not response or not response.text:
            self.logger.error("Error while generating text with coHere")
            return None

        return response.text


    def embed_text(self, text: Union[str, List[str]], document_type: str=None):

        if not self.client:
            self.logger.error("CoHere Client was not set")
            return None

        if isinstance(text, str):
            text = [text]

        if not self.embedding_model_id:
            self.logger.error("Embedding model for CoHere was not set")
            return None

        input_type = CoHereEnums.DOCUMENT.value
        if document_type == DocumentTypeEnum.QUERY.value:
            input_type = CoHereEnums.QUERY.value

        response = self.client.embed(
            model=self.embedding_model_id,
            texts=[ self.process_text(t) for t in text ],
            input_type=input_type,
            embedding_types=['float']
        )

        if not response or not response.embeddings or not response.embeddings.float:
            self.logger.error("Error while embedding text with CoHere")
            return None

        return [ f for f in response.embeddings.float]
    

    def construct_prompt(self, prompt: str, role: str, clean: bool = True):
            return {
                "role": role,
                "text": prompt.strip() if clean else prompt
            }

    def set_rerank_model(self, model_id: str):
        self.rerank_model_id = model_id

    def rerank_documents(self, query: str, documents: list, top_n: int = None):

        if not self.client:
            self.logger.error("CoHere Client was not set")
            return documents

        if not self.rerank_model_id:
            self.logger.error("Rerank model for CoHere was not set")
            return documents

        if not documents:
            return documents

        texts = [self.process_text(doc.text) for doc in documents]

        try:
            response = self.client.rerank(
                model=self.rerank_model_id,
                query=self.process_text(query),
                documents=texts,
                top_n=top_n or len(texts),
            )
        except Exception as e:
            self.logger.error(f"Error while reranking with CoHere: {e}")
            return documents[:top_n] if top_n else documents

        if not response or not response.results:
            self.logger.error("Empty response while reranking with CoHere")
            return documents[:top_n] if top_n else documents

        return [
            documents[result.index] 
            for result in response.results
        ]
