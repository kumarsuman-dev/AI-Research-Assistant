import type { TaskResponse } from './types';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

export async function createTask(payload: {
  query: string;
  require_human_approval: boolean;
  attached_document?: string | null;
}): Promise<TaskResponse> {
  const res = await fetch(`${API_BASE}/api/v1/tasks`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || 'Failed to create task');
  }
  return res.json();
}

export async function listTasks(): Promise<TaskResponse[]> {
  const res = await fetch(`${API_BASE}/api/v1/tasks`);
  if (!res.ok) throw new Error('Failed to load tasks');
  return res.json();
}

export async function approveTask(
  taskId: string,
  approved: boolean,
  feedback?: string
): Promise<TaskResponse> {
  const res = await fetch(`${API_BASE}/api/v1/tasks/${taskId}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ approved, feedback: feedback || null }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || 'Failed to submit approval');
  }
  return res.json();
}

export async function uploadDocument(file: File): Promise<{ filename: string }> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`${API_BASE}/api/v1/documents/upload`, {
    method: 'POST',
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || 'Failed to upload document');
  }
  return res.json();
}
