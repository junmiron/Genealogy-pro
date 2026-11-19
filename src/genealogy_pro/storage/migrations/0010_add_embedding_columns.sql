-- 0010_add_embedding_columns.sql
-- Add a BLOB column to store 384-dim float32 embeddings for each source and evidence row.
-- The vector store lives inside the existing tables so no external vector database is required.
--
-- The column is nullable; rows without an embedding are simply ignored by the retrieval engine.

-- Source embedding column
ALTER TABLE source ADD COLUMN embedding BLOB;

-- Evidence embedding column
ALTER TABLE evidence ADD COLUMN embedding BLOB;

