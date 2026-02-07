-- Create the new table to store the single, overall daily catch index for each report date.
CREATE TABLE IF NOT EXISTS "public"."port_moller_daily_summaries" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "report_date" "date" NOT NULL,
    "overall_daily_catch_index" numeric NOT NULL,
    "created_at" timestamp with time zone DEFAULT "now"() NOT NULL,
    "updated_at" timestamp with time zone DEFAULT "now"() NOT NULL
);

-- Add comments to describe the table and its purpose.
COMMENT ON TABLE "public"."port_moller_daily_summaries" IS 'Stores the single overall daily catch index for a given Port Moller test fishery report date.';

-- Add a primary key to the new table.
ALTER TABLE ONLY "public"."port_moller_daily_summaries"
    ADD CONSTRAINT "port_moller_daily_summaries_pkey" PRIMARY KEY ("id");

-- Add a UNIQUE constraint on 'report_date' to prevent duplicate entries for the same day.
-- This is the key for our de-duplication logic.
ALTER TABLE ONLY "public"."port_moller_daily_summaries"
    ADD CONSTRAINT "port_moller_daily_summaries_report_date_key" UNIQUE ("report_date");

-- Reuse the existing timestamp trigger to automatically update the 'updated_at' column.
CREATE OR REPLACE TRIGGER "set_timestamp_port_moller_daily_summaries"
BEFORE UPDATE ON "public"."port_moller_daily_summaries"
FOR EACH ROW EXECUTE FUNCTION "public"."trigger_set_timestamp"();

-- Grant permissions to the standard Supabase roles.
GRANT ALL ON TABLE "public"."port_moller_daily_summaries" TO "anon";
GRANT ALL ON TABLE "public"."port_moller_daily_summaries" TO "authenticated";
GRANT ALL ON TABLE "public"."port_moller_daily_summaries" TO "service_role";

-- Add a helpful index on the report_date for faster lookups.
CREATE INDEX IF NOT EXISTS "idx_pmds_report_date" ON "public"."port_moller_daily_summaries" USING "btree" ("report_date"); 