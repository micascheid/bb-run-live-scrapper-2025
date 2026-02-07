-- This script sets up the tables required for storing Port Moller catch index data.
-- It is idempotent and safe to run on a database where these tables might partially exist.

-- Ensure the helper function for updating timestamps exists.
-- This is likely already in your database from the main schema setup.
CREATE OR REPLACE FUNCTION "public"."trigger_set_timestamp"() RETURNS "trigger"
    LANGUAGE "plpgsql"
    AS $$
BEGIN
  NEW.updated_at := NOW();
  RETURN NEW;
END;
$$;

-- 1. Create the table for per-station catch indices.
CREATE TABLE IF NOT EXISTS "public"."port_moller_catch_indices" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "report_date" "date" NOT NULL,
    "station_code" "text" NOT NULL,
    "daily_catch_index" numeric NOT NULL,
    "created_at" timestamp with time zone DEFAULT "now"() NOT NULL,
    "updated_at" timestamp with time zone DEFAULT "now"() NOT NULL
);

-- 2. Create the table for the overall daily summary.
CREATE TABLE IF NOT EXISTS "public"."port_moller_daily_summaries" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "report_date" "date" NOT NULL,
    "overall_daily_catch_index" numeric NOT NULL,
    "created_at" timestamp with time zone DEFAULT "now"() NOT NULL,
    "updated_at" timestamp with time zone DEFAULT "now"() NOT NULL
);

-- Add comments for clarity
COMMENT ON TABLE "public"."port_moller_daily_summaries" IS 'Stores the single overall daily catch index for a given Port Moller test fishery report date.';

-- Add primary keys
ALTER TABLE "public"."port_moller_catch_indices" ADD CONSTRAINT "port_moller_catch_indices_pkey" PRIMARY KEY ("id");
ALTER TABLE "public"."port_moller_daily_summaries" ADD CONSTRAINT "port_moller_daily_summaries_pkey" PRIMARY KEY ("id");

-- Add the crucial UNIQUE constraint for de-duplication on the summaries table.
ALTER TABLE "public"."port_moller_daily_summaries" ADD CONSTRAINT "port_moller_daily_summaries_report_date_key" UNIQUE ("report_date");

-- Add a UNIQUE constraint to the indices table to prevent duplicate station entries for the same date.
ALTER TABLE "public"."port_moller_catch_indices" ADD CONSTRAINT "port_moller_catch_indices_report_date_station_code_key" UNIQUE ("report_date", "station_code");

-- Create triggers to automatically update the 'updated_at' column on changes.
CREATE OR REPLACE TRIGGER "set_timestamp_port_moller_catch_indices"
BEFORE UPDATE ON "public"."port_moller_catch_indices"
FOR EACH ROW EXECUTE FUNCTION "public"."trigger_set_timestamp"();

CREATE OR REPLACE TRIGGER "set_timestamp_port_moller_daily_summaries"
BEFORE UPDATE ON "public"."port_moller_daily_summaries"
FOR EACH ROW EXECUTE FUNCTION "public"."trigger_set_timestamp"();

-- Add indexes for faster lookups.
CREATE INDEX IF NOT EXISTS "idx_pmci_date" ON "public"."port_moller_catch_indices" USING "btree" ("report_date");
CREATE INDEX IF NOT EXISTS "idx_pmci_station" ON "public"."port_moller_catch_indices" USING "btree" ("station_code");
CREATE INDEX IF NOT EXISTS "idx_pmds_report_date" ON "public"."port_moller_daily_summaries" USING "btree" ("report_date");

-- Grant permissions to the standard Supabase roles.
GRANT ALL ON TABLE "public"."port_moller_catch_indices" TO "anon", "authenticated", "service_role";
GRANT ALL ON TABLE "public"."port_moller_daily_summaries" TO "anon", "authenticated", "service_role"; 
