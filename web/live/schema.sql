CREATE TABLE `live_events` (
	`event_id` text PRIMARY KEY NOT NULL,
	`run_id` text NOT NULL,
	`sequence` integer NOT NULL,
	`received_ms` integer NOT NULL,
	`case_id` text NOT NULL,
	`kind` text NOT NULL,
	`passed` integer NOT NULL,
	`evidence` text NOT NULL
);
--> statement-breakpoint
CREATE INDEX `live_events_received` ON `live_events` (`received_ms`);--> statement-breakpoint
CREATE TABLE `live_runs` (
	`run_id` text PRIMARY KEY NOT NULL,
	`sequence` integer NOT NULL,
	`started_ms` integer NOT NULL,
	`received_ms` integer NOT NULL,
	`completed` integer NOT NULL,
	`mismatches` integer NOT NULL,
	`snapshot` text NOT NULL,
	`payload_hash` text NOT NULL
);
--> statement-breakpoint
CREATE INDEX `live_runs_started` ON `live_runs` (`started_ms`);