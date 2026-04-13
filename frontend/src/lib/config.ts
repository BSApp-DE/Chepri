import { env } from '$env/dynamic/public';

export const API_URL = (env.PUBLIC_API_URL ?? 'http://localhost:8000/api').replace(/\/$/, '');
export const ALLOW_REGISTRATION = env.PUBLIC_ALLOW_REGISTRATION !== 'false';
