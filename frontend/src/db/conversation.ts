import ky from 'ky';
import { backendUrl } from '@/agent/agent';

export interface Conversation {
    id: number;
    title: string;
    created_at: string;
    updated_at: string;
}

export interface ConversationMessage {
    role: 'user' | 'assistant';
    content: string;
}

export async function getConversations(signal?: AbortSignal): Promise<Conversation[]> {
    const response = await ky.get<Conversation[]>(`${backendUrl}/api/v1/conversations`, { signal });
    return await response.json();
}

export async function getMessages(conversationId: number, signal?: AbortSignal): Promise<ConversationMessage[]> {
    const response = await ky.get<ConversationMessage[]>(`${backendUrl}/api/v1/conversations/${conversationId}/messages`, { signal });
    return await response.json();
}

export async function deleteConversation(conversationId: number): Promise<void> {
    await ky.delete(`${backendUrl}/api/v1/conversations/${conversationId}`, { retry: 0 });
}
