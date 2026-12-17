/**
 * HTTP client for Spotter Weather Routing backend API.
 */

const RAW_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, '');

export class ApiError extends Error {
  /**
   * @param {string} message
   * @param {{ status?: number, details?: unknown }} [options]
   */
  constructor(message, { status = 0, details = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
  }
}

/**
 * Extract a clear human-readable message from JSON error payloads returned by Django/DRF.
 *
 * @param {unknown} payload
 * @param {number} status
 * @returns {string}
 */
function extractErrorMessage(payload, status) {
  if (!payload) {
    return `Request failed with status ${status}.`;
  }
  if (typeof payload === 'string') {
    return payload;
  }
  if (typeof payload === 'object') {
    if (typeof payload.detail === 'string' && payload.detail.trim()) {
      return payload.detail;
    }
    if (typeof payload.error === 'string' && payload.error.trim()) {
      return payload.error;
    }
    if (typeof payload.message === 'string' && payload.message.trim()) {
      return payload.message;
    }

    // Handle DRF field validation errors: { field: ["msg1", ...] }
    const fieldMessages = [];
    for (const [field, value] of Object.entries(payload)) {
      if (Array.isArray(value) && value.length > 0) {
        const label = field === 'non_field_errors' ? '' : `${field.replace(/_/g, ' ')}: `;
        fieldMessages.push(`${label}${value.join(', ')}`);
      } else if (typeof value === 'string' && value.trim()) {
        const label = field === 'non_field_errors' ? '' : `${field.replace(/_/g, ' ')}: `;
        fieldMessages.push(`${label}${value}`);
      }
    }
    if (fieldMessages.length > 0) {
      return fieldMessages.join(' · ');
    }
  }
  return `Request failed with status ${status}.`;
}

/**
 * Analyze up to 3 routes between origin and destination with weather risk evaluation.
 *
 * @param {{
 *   origin: string,
 *   destination: string,
 *   departure_time: string,
 *   load_weight: number | string,
 *   interval_miles: number | string,
 * }} payload
 * @param {{ signal?: AbortSignal }} [options]
 * @returns {Promise<object>}
 */
export async function analyzeRoutes(payload, { signal } = {}) {
  const endpoint = `${API_BASE_URL}/api/routes/analyze/`;

  let response;
  try {
    response = await fetch(endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({
        origin: String(payload.origin ?? '').trim(),
        destination: String(payload.destination ?? '').trim(),
        departure_time: String(payload.departure_time ?? '').trim(),
        load_weight: Number(payload.load_weight),
        interval_miles: Number(payload.interval_miles),
      }),
      signal,
    });
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw err;
    }
    throw new ApiError(
      'Unable to reach the routing service. Please check that the backend server is running and try again.',
      { status: 0, details: err },
    );
  }

  let data = null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  } else {
    try {
      const text = await response.text();
      data = text || null;
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    throw new ApiError(extractErrorMessage(data, response.status), {
      status: response.status,
      details: data,
    });
  }

  return data;
}

/**
 * Fetch city and state autocomplete suggestions from the Django backend.
 *
 * @param {string} query
 * @param {{ signal?: AbortSignal }} [options]
 * @returns {Promise<Array<{ label: string, city: string, state: string, country: string, timezone: string }>>}
 */
export async function suggestLocations(query, { signal } = {}) {
  const trimmed = String(query ?? '').trim();
  if (trimmed.length < 2) {
    return [];
  }
  const endpoint = `${API_BASE_URL}/api/locations/suggest/?q=${encodeURIComponent(trimmed)}`;
  try {
    const response = await fetch(endpoint, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal,
    });
    if (!response.ok) {
      return [];
    }
    const data = await response.json();
    return Array.isArray(data?.suggestions) ? data.suggestions : [];
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw err;
    }
    return [];
  }
}
