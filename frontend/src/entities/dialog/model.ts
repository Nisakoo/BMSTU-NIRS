export interface DialogSummary {
  dialogId: string;
  title: string | null;
  updatedAt: string;
}

export interface DialogMessage {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  feedback: number | null;
  report: 'sent' | 'reviewed' | null;
  audioVoices: string[];
  artifact?: StoryRef;
}

export interface StoryRef {
  storyId: string;
  versionId: string;
  number: number;
  title: string;
}

export interface StoryVersion extends StoryRef {
  audioVoices: string[];
  text: string;
  format: 'plain_text' | 'markdown';
  pinnedVersionId: string | null;
}

export interface StorySummary {
  latest: StoryRef;
  updatedAt: string;
  pinnedVersionId: string | null;
  pinned: StoryRef | null;
  pinnedAt: string | null;
}

export interface ReportNewsItem {
  reportId: number;
  dialogId: string | null;
  dialogTitle: string | null;
}

export type DialogEventType = 'ready' | 'message_start' | 'message_delta' | 'message_end' | 'message_error' | 'resync';

export type DialogRunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'interrupted';

export interface DialogRun {
  runId: string;
  status: DialogRunStatus;
  messageId: number | null;
}
