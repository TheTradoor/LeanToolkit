import { sqliteTable, text, integer, index } from 'drizzle-orm/sqlite-core';
export const liveRuns = sqliteTable('live_runs', {
  runId:text('run_id').primaryKey(), sequence:integer('sequence').notNull(), startedMs:integer('started_ms').notNull(),
  receivedMs:integer('received_ms').notNull(), completed:integer('completed').notNull(), mismatches:integer('mismatches').notNull(),
  snapshot:text('snapshot').notNull(), payloadHash:text('payload_hash').notNull(),
}, t=>[index('live_runs_started').on(t.startedMs)]);
export const liveEvents = sqliteTable('live_events', {
  eventId:text('event_id').primaryKey(), runId:text('run_id').notNull(), sequence:integer('sequence').notNull(),
  receivedMs:integer('received_ms').notNull(), caseId:text('case_id').notNull(), kind:text('kind').notNull(), passed:integer('passed').notNull(), evidence:text('evidence').notNull(),
}, t=>[index('live_events_received').on(t.receivedMs)]);
