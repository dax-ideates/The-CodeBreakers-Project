import { forwardToFastApi } from '../../server/fastapi.js';

export function POST(request) {
  return forwardToFastApi(request, 'upload/complete');
}
