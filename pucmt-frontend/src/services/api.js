import axios from 'axios';

const BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

const client = axios.create({
  baseURL: BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
    'X-API-Key': process.env.REACT_APP_API_KEY || '',
  },
});

client.interceptors.response.use(
  (res) => res.data,
  async (err) => {
    // Blob-typed requests (exports) also get a Blob-typed error body on
    // failure, not parsed JSON — read it as text before falling back to
    // the normal err.response.data.detail extraction below.
    let data = err.response?.data;
    if (data instanceof Blob && data.type.includes('json')) {
      try {
        data = JSON.parse(await data.text());
      } catch {
        data = null;
      }
    }
    const msg =
      data?.detail ||
      data?.message ||
      err.message ||
      'Unknown API error';
    const error = new Error(msg);
    error.status = err.response?.status;
    return Promise.reject(error);
  }
);

export const fetchClusters = (filters = {}) => {
  console.log('Fetching clusters with filters:', filters);
  return client.get('/clusters', { params: filters });
};

export const fetchTopClusters = (country = null, limit = 100, level = null, state = null) =>
  client.get('/clusters/top', { params: { country, limit, level, state } });

export const fetchClusterById = (id) => client.get(`/clusters/${id}`);

export const fetchHeatmap = (country = null, level = null) =>
  client.get('/heatmap', { params: { country, level } });

export const fetchCountries = () => client.get('/countries');

export const fetchStates = (country) =>
  client.get('/states', { params: { country } });

export const exportClusters = (filters = {}, format = 'csv') =>
  client.get('/clusters/export', { params: { ...filters, format }, responseType: 'blob' });

export const exportCluster = (id, format = 'csv') =>
  client.get(`/clusters/${id}/export`, { params: { format }, responseType: 'blob' });

export default client;
