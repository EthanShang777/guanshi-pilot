export default String.raw`CREATE TABLE "kh_boards" (
	"owner_id" text NOT NULL,
	"id" text NOT NULL,
	"title" text NOT NULL,
	"revision" integer NOT NULL,
	"updated_at" text NOT NULL,
	"document_json" text NOT NULL,
	"last_mutation_id" text NOT NULL,
	"last_mutation_fingerprint" text NOT NULL,
	PRIMARY KEY("owner_id", "id")
);
--> statement-breakpoint
CREATE INDEX "kh_boards_owner_updated_idx" ON "kh_boards" ("owner_id","updated_at");
CREATE TABLE "kh_research_turns" (
	"owner_id" text NOT NULL,
	"id" text NOT NULL,
	"board_id" text NOT NULL,
	"fingerprint" text NOT NULL,
	"prompt" text NOT NULL,
	"mode" text NOT NULL,
	"context_json" text NOT NULL,
	"answer" text NOT NULL,
	"candidates_json" text NOT NULL,
	"status" text NOT NULL,
	"error_json" text,
	"usage_json" text,
	"model" text NOT NULL,
	"created_at" text NOT NULL,
	"updated_at" text NOT NULL,
	PRIMARY KEY("owner_id", "id")
);
--> statement-breakpoint
CREATE INDEX "kh_research_owner_board_created_idx" ON "kh_research_turns" ("owner_id","board_id","created_at");--> statement-breakpoint
CREATE INDEX "kh_research_owner_created_idx" ON "kh_research_turns" ("owner_id","created_at");--> statement-breakpoint
CREATE UNIQUE INDEX "kh_research_one_active_owner_idx" ON "kh_research_turns" ("owner_id") WHERE "kh_research_turns"."status" = 'streaming';
ALTER TABLE "kh_research_turns" ADD "research_meta_json" text DEFAULT '{}' NOT NULL;
ALTER TABLE "kh_boards" ADD "deleted_at" text;
CREATE TABLE "kh_attachments" (
	"owner_id" text NOT NULL,
	"id" text NOT NULL,
	"board_id" text NOT NULL,
	"name" text NOT NULL,
	"mime_type" text NOT NULL,
	"size" integer NOT NULL,
	"sha256" text NOT NULL,
	"object_key" text NOT NULL,
	"status" text NOT NULL,
	"created_at" text NOT NULL,
	"updated_at" text NOT NULL,
	PRIMARY KEY("owner_id", "id")
);
--> statement-breakpoint
CREATE INDEX "kh_attachments_owner_board_created_idx" ON "kh_attachments" ("owner_id","board_id","created_at");
`;
