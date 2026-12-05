Base: frontend-bind bd132c3eed734c656fc37af8afe20eec5692ce7a (clean clone).
React/Vite and FastAPI confirmed. Routes are /upload and /chat, without /api.
1. Add bounded server-only Olostep import with exact-host HTTPS validation.
2. Reuse embeddings and source-isolated retrieval; preserve web citation metadata.
3. Add exclusive PDF/link entry modes with confirmation when clearing work.
4. Verify offline provider mocks, API/chat isolation, PDF regression and Vite build.
5. Commit relevant files locally and deliver a portable patch through Library.
No live API calls, .env reads, pushes, merges, deployments, or main changes.
