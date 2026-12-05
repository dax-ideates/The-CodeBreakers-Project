export async function forwardToFastApi(request, endpoint) {
  const baseUrl = process.env.CLEARCLAUSE_API_URL;
  const responseHeaders = new Headers({ 'Cache-Control': 'no-store' });

  if (!baseUrl) {
    return Response.json(
      { detail: 'The ClearClause API is not configured.' },
      { status: 503, headers: responseHeaders },
    );
  }

  const headers = new Headers();
  const contentType = request.headers.get('content-type');
  if (contentType) headers.set('Content-Type', contentType);

  try {
    const base = baseUrl.endsWith('/') ? baseUrl : baseUrl + '/';
    const upstream = await fetch(new URL(endpoint, base), {
      method: 'POST',
      headers,
      body: await request.arrayBuffer(),
      redirect: 'error',
      signal: request.signal,
    });

    const upstreamContentType = upstream.headers.get('content-type');
    if (upstreamContentType) responseHeaders.set('Content-Type', upstreamContentType);
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch {
    return Response.json(
      { detail: 'The ClearClause API is temporarily unavailable. Try again in a moment.' },
      { status: 502, headers: responseHeaders },
    );
  }
}
