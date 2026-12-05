import axios from "axios";

export const api = axios.create({
  baseURL: "/api",
  withCredentials: true,
  headers: { "X-PwnCortex": "1" },
  timeout: 310000,
});

let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn;
}

api.interceptors.response.use(
  (r) => r,
  (error) => {
    const status = error.response?.status;
    const url = error.config?.url || "";
    if (status === 401 && !url.startsWith("/auth/")) onUnauthorized();
    return Promise.reject(error);
  },
);

/** Human-readable message from an API error (FastAPI `detail`, network, timeout). */
export function errorMessage(error) {
  if (!error) return "";
  const r = error.response;
  if (!r) {
    if (error.code === "ECONNABORTED") return "A requisição demorou demais e foi cancelada.";
    return "Sem resposta do servidor. Verifique se a API está rodando.";
  }
  const d = r.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d.length) {
    return d
      .map((x) => {
        const field = (x.loc || []).filter((p) => p !== "body").join(".");
        return field ? `${field}: ${x.msg}` : x.msg;
      })
      .join("; ");
  }
  if (r.status === 413) return "Arquivo grande demais para o servidor.";
  return `Erro ${r.status}.`;
}

export const get = (url, params) => api.get(url, { params }).then((r) => r.data);
export const post = (url, body, config) => api.post(url, body, config).then((r) => r.data);
export const patch = (url, body) => api.patch(url, body).then((r) => r.data);
export const put = (url, body) => api.put(url, body).then((r) => r.data);
export const del = (url) => api.delete(url).then((r) => r.data);

export function upload(url, file, fields = {}, onProgress) {
  const form = new FormData();
  form.append("file", file);
  for (const [k, v] of Object.entries(fields)) if (v !== undefined && v !== null) form.append(k, v);
  return api
    .post(url, form, {
      onUploadProgress: onProgress ? (e) => e.total && onProgress(Math.round((100 * e.loaded) / e.total)) : undefined,
    })
    .then((r) => r.data);
}

/** Fetch a binary endpoint (PDF) as an object URL. Caller revokes it. */
export async function blobUrl(url, config = {}) {
  const r = await api.request({ url, responseType: "blob", ...config });
  return { url: URL.createObjectURL(r.data), headers: r.headers };
}

/** Error text from a request made with responseType "blob" (the body is a Blob, not JSON). */
export async function blobError(e) {
  const data = e?.response?.data;
  if (data instanceof Blob) {
    try {
      const detail = JSON.parse(await data.text()).detail;
      if (typeof detail === "string") return detail;
    } catch {
      /* not JSON: fall through to the generic message */
    }
  }
  return e?.response ? null : errorMessage(e);
}

export const attachmentUrl = (projectId, id) => `/api/projects/${projectId}/attachments/${id}`;
