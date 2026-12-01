
export async function api(path: string, body?: unknown): Promise<Response> {
  const response = await fetch(`/api/${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    ...(body instanceof FormData
      ? { body }
      : body === undefined
        ? {}
        : {
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === 'string' ? error.detail : 'InternIQ could not complete the request.');
  }
  return response;
}
