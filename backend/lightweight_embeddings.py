import numpy as np
import os
from typing import List, Dict, Any
from sklearn.metrics.pairwise import cosine_similarity
import google.generativeai as genai
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# Configure Gemini API
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
    print("✅ Gemini API configured for embeddings")

class LightweightEmbeddings:
    def __init__(self):
        self.embedding_model = "models/embedding-001"  # Correct Gemini embedding model
        self.embedding_dimension = 768  # Gemini embedding-001 dimension
        self.use_gemini = bool(GEMINI_API_KEY)
        print(f"✅ Embeddings initialized: {'Gemini API' if self.use_gemini else 'Fallback mode'}")
    
    def _get_gemini_embedding(self, text: str) -> List[float]:
        """Get embedding from Gemini API for a single text"""
        try:
            result = genai.embed_content(
                model=self.embedding_model,
                content=text,
                task_type="retrieval_document"
            )
            return result['embedding']
        except Exception as e:
            print(f"❌ Gemini embedding error: {e}")
            return None
    
    def _get_gemini_query_embedding(self, query: str) -> List[float]:
        """Get embedding from Gemini API for a query"""
        try:
            result = genai.embed_content(
                model=self.embedding_model,
                content=query,
                task_type="retrieval_query"
            )
            return result['embedding']
        except Exception as e:
            print(f"❌ Gemini query embedding error: {e}")
            return None
    
    def get_embeddings_tfidf(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings using Gemini Text Embeddings API"""
        if not texts:
            return []
        
        if not self.use_gemini:
            print("⚠️ Gemini API not available, using fallback embeddings")
            return self._simple_word_embeddings(texts)
        
        try:
            embeddings = []
            for i, text in enumerate(texts):
                if i % 10 == 0:
                    print(f"📊 Processing embedding {i+1}/{len(texts)}")
                
                embedding = self._get_gemini_embedding(text)
                if embedding:
                    embeddings.append(embedding)
                else:
                    # Fallback to zero vector if embedding fails
                    embeddings.append([0.0] * self.embedding_dimension)
            
            print(f"✅ Generated {len(embeddings)} Gemini embeddings (dimension: {self.embedding_dimension})")
            return embeddings
            
        except Exception as e:
            print(f"❌ Error generating Gemini embeddings: {e}")
            return self._simple_word_embeddings(texts)
    
    def _simple_word_embeddings(self, texts: List[str]) -> List[List[float]]:
        """Fallback: Simple word-based embeddings with fixed dimensions"""
        all_words = set()
        for text in texts:
            words = text.lower().split()
            all_words.update(words)
        
        # Use top words for consistency
        word_list = sorted(list(all_words))[:self.embedding_dimension]
        
        # Pad to exactly embedding_dimension
        while len(word_list) < self.embedding_dimension:
            word_list.append(f"pad_{len(word_list)}")
        
        embeddings = []
        for text in texts:
            words = set(text.lower().split())
            embedding = [1.0 if word in words else 0.0 for word in word_list]
            embeddings.append(embedding)
        
        return embeddings
    
    def get_query_embedding(self, query: str) -> List[float]:
        """Get embedding for a single query"""
        if not self.use_gemini:
            print("⚠️ Gemini API not available for query, using fallback")
            return self._simple_word_embeddings([query])[0]
        
        try:
            embedding = self._get_gemini_query_embedding(query)
            if embedding:
                print(f"✅ Generated Gemini query embedding (dimension: {len(embedding)})")
                return embedding
            else:
                return self._simple_word_embeddings([query])[0]
        except Exception as e:
            print(f"❌ Error generating query embedding: {e}")
            return self._simple_word_embeddings([query])[0]
    
    def find_relevant_chunks(self, query: str, document_chunks: List[str], 
                           document_embeddings: List[List[float]], top_k: int = 3) -> List[dict]:
        """Find most relevant chunks using cosine similarity"""
        try:
            if not document_chunks or not document_embeddings:
                print("❌ No document chunks or embeddings provided")
                return []
            
            # Get query embedding
            query_embedding = self.get_query_embedding(query)
            
            if not query_embedding or all(x == 0 for x in query_embedding):
                print("❌ Failed to generate query embedding, using keyword search")
                return self._simple_keyword_search(query, document_chunks, top_k)
            
            # Calculate cosine similarities
            similarities = []
            query_embedding_np = np.array(query_embedding).reshape(1, -1)
            
            for i, doc_emb in enumerate(document_embeddings):
                try:
                    # Ensure same dimensions
                    if len(doc_emb) != len(query_embedding):
                        print(f"⚠️ Dimension mismatch: query={len(query_embedding)}, doc={len(doc_emb)}")
                        continue
                    
                    doc_emb_np = np.array(doc_emb).reshape(1, -1)
                    
                    # Handle zero vectors
                    if np.all(query_embedding_np == 0) or np.all(doc_emb_np == 0):
                        similarity = 0.0
                    else:
                        similarity = cosine_similarity(query_embedding_np, doc_emb_np)[0][0]
                    
                    similarities.append((i, similarity))
                    
                except Exception as e:
                    print(f"❌ Error computing similarity for chunk {i}: {e}")
                    continue
            
            if not similarities:
                print("❌ No valid similarities computed, using keyword search")
                return self._simple_keyword_search(query, document_chunks, top_k)
            
            # Sort by similarity and take top k
            similarities.sort(key=lambda x: x[1], reverse=True)
            
            results = []
            for idx, sim_score in similarities[:top_k]:
                if sim_score > 0.3:  # Threshold for Gemini embeddings
                    results.append({
                        'chunk_index': int(idx),
                        'content': document_chunks[idx],
                        'relevance_score': float(sim_score)
                    })
            
            print(f"✅ Found {len(results)} relevant chunks with scores: {[r['relevance_score'] for r in results]}")
            
            # If no results from embedding search, try keyword search
            if not results:
                print("❌ No relevant chunks found with embeddings, trying keyword search")
                return self._simple_keyword_search(query, document_chunks, top_k)
            
            return results
            
        except Exception as e:
            print(f"❌ Error in relevance search: {e}")
            return self._simple_keyword_search(query, document_chunks, top_k)
    
    def _simple_keyword_search(self, query: str, chunks: List[str], top_k: int = 3) -> List[dict]:
        """Fallback: Simple keyword-based search"""
        try:
            query_words = set(query.lower().split())
            
            chunk_scores = []
            for i, chunk in enumerate(chunks):
                chunk_words = set(chunk.lower().split())
                score = len(query_words.intersection(chunk_words)) / len(query_words) if query_words else 0
                chunk_scores.append((i, score))
            
            # Sort by score and take top k
            chunk_scores.sort(key=lambda x: x[1], reverse=True)
            
            results = []
            for idx, score in chunk_scores[:top_k]:
                if score > 0:
                    results.append({
                        'chunk_index': idx,
                        'content': chunks[idx],
                        'relevance_score': score
                    })
            
            return results
            
        except Exception as e:
            print(f"Error in keyword search: {e}")
            return []

# Global embeddings instance
embeddings_engine = LightweightEmbeddings()