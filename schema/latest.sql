

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;


CREATE SCHEMA IF NOT EXISTS "public";


ALTER SCHEMA "public" OWNER TO "pg_database_owner";


COMMENT ON SCHEMA "public" IS 'standard public schema';



CREATE TYPE "public"."district_type" AS ENUM (
    '321 - Ugashik',
    '322 - Egegik',
    '324 - Naknek-Kvichak',
    '325 - Nushagak',
    '326 - Togiak'
);


ALTER TYPE "public"."district_type" OWNER TO "postgres";


CREATE TYPE "public"."gear_type" AS ENUM (
    'drift gillnet',
    'set gillnet',
    'both'
);


ALTER TYPE "public"."gear_type" OWNER TO "postgres";


CREATE TYPE "public"."report_type" AS ENUM (
    'announcement',
    'port_moller',
    'update'
);


ALTER TYPE "public"."report_type" OWNER TO "postgres";


CREATE TYPE "public"."species_type" AS ENUM (
    'Sockeye',
    'Chinook',
    'Chum',
    'Coho',
    'Pink'
);


ALTER TYPE "public"."species_type" OWNER TO "postgres";


CREATE OR REPLACE FUNCTION "public"."trigger_set_scraped_timestamp"() RETURNS "trigger"
    LANGUAGE "plpgsql"
    AS $$
BEGIN
  NEW.scraped_at := NOW();
  RETURN NEW;
END;
$$;


ALTER FUNCTION "public"."trigger_set_scraped_timestamp"() OWNER TO "postgres";


CREATE OR REPLACE FUNCTION "public"."trigger_set_timestamp"() RETURNS "trigger"
    LANGUAGE "plpgsql"
    AS $$
BEGIN
  NEW.updated_at := NOW();
  RETURN NEW;
END;
$$;


ALTER FUNCTION "public"."trigger_set_timestamp"() OWNER TO "postgres";

SET default_tablespace = '';

SET default_table_access_method = "heap";


CREATE TABLE IF NOT EXISTS "public"."district_announcement_content" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "report_id" "uuid" NOT NULL,
    "district_id" "uuid" NOT NULL,
    "district_specific_text" "text",
    "created_at" timestamp with time zone DEFAULT "now"(),
    "updated_at" timestamp with time zone DEFAULT "now"()
);


ALTER TABLE "public"."district_announcement_content" OWNER TO "postgres";


COMMENT ON TABLE "public"."district_announcement_content" IS 'Stores the full text content extracted by the LLM for a specific main district within a given fishing report (announcement).';



CREATE TABLE IF NOT EXISTS "public"."districts" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "name" "text" NOT NULL,
    "adf_g_code" "text",
    "sort_order" integer
);


ALTER TABLE "public"."districts" OWNER TO "postgres";


COMMENT ON TABLE "public"."districts" IS 'Master table for main fishing districts.';



CREATE TABLE IF NOT EXISTS "public"."drift_fleet_status" (
    "district_id" "uuid" NOT NULL,
    "boats_now" integer NOT NULL,
    "permits_now" integer NOT NULL,
    "d_permits_now" integer NOT NULL,
    "boats_48h" integer NOT NULL,
    "permits_48h" integer NOT NULL,
    "d_permits_48h" integer NOT NULL,
    "scraped_at" timestamp with time zone DEFAULT "now"() NOT NULL,
    CONSTRAINT "drift_fleet_status_boats_48h_check" CHECK (("boats_48h" >= 0)),
    CONSTRAINT "drift_fleet_status_boats_now_check" CHECK (("boats_now" >= 0)),
    CONSTRAINT "drift_fleet_status_d_permits_48h_check" CHECK (("d_permits_48h" >= 0)),
    CONSTRAINT "drift_fleet_status_d_permits_now_check" CHECK (("d_permits_now" >= 0)),
    CONSTRAINT "drift_fleet_status_permits_48h_check" CHECK (("permits_48h" >= 0)),
    CONSTRAINT "drift_fleet_status_permits_now_check" CHECK (("permits_now" >= 0))
);


ALTER TABLE "public"."drift_fleet_status" OWNER TO "postgres";


CREATE TABLE IF NOT EXISTS "public"."escapement" (
    "id" integer NOT NULL,
    "stream_name" character varying(100) NOT NULL,
    "count_daily" integer NOT NULL,
    "count_cumulative" integer NOT NULL,
    "species_desc" "public"."species_type" NOT NULL,
    "count_date" timestamp without time zone NOT NULL,
    "count_year" integer NOT NULL,
    "created_at" timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT "chk_count_cumulative" CHECK (("count_cumulative" >= 0)),
    CONSTRAINT "chk_count_daily" CHECK (("count_daily" >= 0)),
    CONSTRAINT "chk_count_year" CHECK (("count_year" >= 2000))
);


ALTER TABLE "public"."escapement" OWNER TO "postgres";


CREATE SEQUENCE IF NOT EXISTS "public"."escapement_id_seq"
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER TABLE "public"."escapement_id_seq" OWNER TO "postgres";


ALTER SEQUENCE "public"."escapement_id_seq" OWNED BY "public"."escapement"."id";



CREATE TABLE IF NOT EXISTS "public"."fishing_reports" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "report_type" "public"."report_type" NOT NULL,
    "announcement_number" "text",
    "date_issued" "date" NOT NULL,
    "time_issued" time without time zone NOT NULL,
    "source_office" character varying(100),
    "created_at" timestamp with time zone DEFAULT "now"(),
    "updated_at" timestamp with time zone DEFAULT "now"(),
    "raw_pdf_path" "text",
    "pdf_text" "text",
    "pdf_url" "text"
);


ALTER TABLE "public"."fishing_reports" OWNER TO "postgres";


CREATE TABLE IF NOT EXISTS "public"."in_season_harvest" (
    "id" integer NOT NULL,
    "catch_year" integer NOT NULL,
    "district_name" "public"."district_type" NOT NULL,
    "species_desc" "public"."species_type" NOT NULL,
    "count" integer NOT NULL,
    "deliveries" integer NOT NULL,
    "created_at" timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT "chk_catch_year" CHECK (("catch_year" >= 2000)),
    CONSTRAINT "chk_count" CHECK (("count" >= 0)),
    CONSTRAINT "chk_deliveries" CHECK (("deliveries" >= 0))
);


ALTER TABLE "public"."in_season_harvest" OWNER TO "postgres";


CREATE SEQUENCE IF NOT EXISTS "public"."in_season_harvest_id_seq"
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER TABLE "public"."in_season_harvest_id_seq" OWNER TO "postgres";


ALTER SEQUENCE "public"."in_season_harvest_id_seq" OWNED BY "public"."in_season_harvest"."id";



CREATE TABLE IF NOT EXISTS "public"."marine_forecast_advisories" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "forecast_id" "uuid",
    "advisory_text" "text" NOT NULL
);


ALTER TABLE "public"."marine_forecast_advisories" OWNER TO "postgres";


CREATE TABLE IF NOT EXISTS "public"."marine_forecast_periods" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "forecast_id" "uuid",
    "sequence" integer NOT NULL,
    "period_name" character varying(100) NOT NULL,
    "forecast_text" "text",
    "wind_direction" character varying(10),
    "wind_speed_kts" integer,
    "wave_height_ft" integer,
    CONSTRAINT "chk_marine_wave_height" CHECK (("wave_height_ft" >= 0)),
    CONSTRAINT "chk_marine_wind_speed" CHECK (("wind_speed_kts" >= 0))
);


ALTER TABLE "public"."marine_forecast_periods" OWNER TO "postgres";


CREATE TABLE IF NOT EXISTS "public"."marine_forecasts" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "zone_id" character varying(10) NOT NULL,
    "zone_name" character varying(255),
    "fetched_at" timestamp with time zone DEFAULT "now"() NOT NULL
);


ALTER TABLE "public"."marine_forecasts" OWNER TO "postgres";


CREATE TABLE IF NOT EXISTS "public"."port_moller_catch_indices" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "report_date" "date" NOT NULL,
    "station_code" "text" NOT NULL,
    "daily_catch_index" numeric NOT NULL,
    "created_at" timestamp with time zone DEFAULT "now"() NOT NULL,
    "updated_at" timestamp with time zone DEFAULT "now"() NOT NULL
);


ALTER TABLE "public"."port_moller_catch_indices" OWNER TO "postgres";


CREATE TABLE IF NOT EXISTS "public"."port_moller_daily_summaries" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "report_date" "date" NOT NULL,
    "overall_daily_catch_index" numeric NOT NULL,
    "created_at" timestamp with time zone DEFAULT "now"() NOT NULL,
    "updated_at" timestamp with time zone DEFAULT "now"() NOT NULL
);


ALTER TABLE "public"."port_moller_daily_summaries" OWNER TO "postgres";


COMMENT ON TABLE "public"."port_moller_daily_summaries" IS 'Stores the single overall daily catch index for a given Port Moller test fishery report date.';



CREATE TABLE IF NOT EXISTS "public"."port_moller_fish_counts" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "port_moller_report_id" "uuid" NOT NULL,
    "sampled" integer,
    "analyzed" integer,
    "adequate_data" integer,
    "created_at" timestamp with time zone DEFAULT "now"()
);


ALTER TABLE "public"."port_moller_fish_counts" OWNER TO "postgres";


COMMENT ON TABLE "public"."port_moller_fish_counts" IS 'Fish count statistics (sampled, analyzed, adequate data) for a specific Port Moller report.';



CREATE TABLE IF NOT EXISTS "public"."port_moller_reports" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "report_id" "uuid" NOT NULL,
    "test_fishery_time_period" "text",
    "created_at" timestamp with time zone DEFAULT "now"(),
    "updated_at" timestamp with time zone DEFAULT "now"(),
    "stations" "text"
);


ALTER TABLE "public"."port_moller_reports" OWNER TO "postgres";


COMMENT ON TABLE "public"."port_moller_reports" IS 'Summary information for a Port Moller Test Fishery report, linked to a main fishing_reports entry.';



CREATE TABLE IF NOT EXISTS "public"."port_moller_stock_composition" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "port_moller_report_id" "uuid" NOT NULL,
    "reporting_group" "text" NOT NULL,
    "estimate" numeric NOT NULL,
    "confidence_interval_lower" numeric,
    "confidence_interval_upper" numeric,
    "created_at" timestamp with time zone DEFAULT "now"()
);


ALTER TABLE "public"."port_moller_stock_composition" OWNER TO "postgres";


COMMENT ON TABLE "public"."port_moller_stock_composition" IS 'Genetic stock composition estimates for different reporting groups from a Port Moller report.';



CREATE TABLE IF NOT EXISTS "public"."report_officials" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "report_id" "uuid",
    "name" character varying(100) NOT NULL,
    "title" character varying(200),
    "official_type" character varying(50)
);


ALTER TABLE "public"."report_officials" OWNER TO "postgres";


CREATE TABLE IF NOT EXISTS "public"."report_processing" (
    "id" "uuid" DEFAULT "extensions"."uuid_generate_v4"() NOT NULL,
    "pdf_url" "text" NOT NULL,
    "pdf_filename" character varying(255) NOT NULL,
    "processed" boolean DEFAULT false,
    "processing_date" timestamp with time zone,
    "error_message" "text",
    "created_at" timestamp with time zone DEFAULT "now"()
);


ALTER TABLE "public"."report_processing" OWNER TO "postgres";


CREATE TABLE IF NOT EXISTS "public"."sockeye_per_drift_delivery" (
    "id" bigint NOT NULL,
    "report_date" "date" NOT NULL,
    "district_id" "uuid" NOT NULL,
    "sockeye_per_delivery" integer NOT NULL,
    "created_at" timestamp with time zone DEFAULT "now"() NOT NULL
);


ALTER TABLE "public"."sockeye_per_drift_delivery" OWNER TO "postgres";


COMMENT ON TABLE "public"."sockeye_per_drift_delivery" IS 'Stores the daily sockeye per drift delivery data for each district.';



COMMENT ON COLUMN "public"."sockeye_per_drift_delivery"."report_date" IS 'The date the data was reported for, extracted from the page heading.';



COMMENT ON COLUMN "public"."sockeye_per_drift_delivery"."district_id" IS 'Foreign key linking to the districts table.';



COMMENT ON COLUMN "public"."sockeye_per_drift_delivery"."sockeye_per_delivery" IS 'The calculated sockeye per drift delivery value.';



ALTER TABLE "public"."sockeye_per_drift_delivery" ALTER COLUMN "id" ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME "public"."sockeye_per_drift_delivery_id_seq"
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);



CREATE TABLE IF NOT EXISTS "public"."total_run" (
    "id" integer NOT NULL,
    "district" character varying(100) NOT NULL,
    "catch_daily" integer NOT NULL,
    "catch_cumulative" integer NOT NULL,
    "escapement_daily" integer NOT NULL,
    "escapement_cumulative" integer NOT NULL,
    "in_river_estimate" integer NOT NULL,
    "total_run" integer NOT NULL,
    "created_at" timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT "chk_catch_cumulative" CHECK (("catch_cumulative" >= 0)),
    CONSTRAINT "chk_catch_daily" CHECK (("catch_daily" >= 0)),
    CONSTRAINT "chk_escapement_cumulative" CHECK (("escapement_cumulative" >= 0)),
    CONSTRAINT "chk_escapement_daily" CHECK (("escapement_daily" >= 0)),
    CONSTRAINT "chk_total_run" CHECK (("total_run" >= 0))
);


ALTER TABLE "public"."total_run" OWNER TO "postgres";


CREATE SEQUENCE IF NOT EXISTS "public"."total_run_id_seq"
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER TABLE "public"."total_run_id_seq" OWNER TO "postgres";


ALTER SEQUENCE "public"."total_run_id_seq" OWNED BY "public"."total_run"."id";



CREATE OR REPLACE VIEW "public"."view_district_latest_announcement_info" AS
 WITH "ranked_district_content" AS (
         SELECT "dac"."district_id",
            "fr"."id" AS "report_id",
            "fr"."date_issued",
            "fr"."time_issued",
            "fr"."announcement_number",
            "row_number"() OVER (PARTITION BY "dac"."district_id" ORDER BY ("fr"."date_issued" + "fr"."time_issued") DESC) AS "rn"
           FROM ("public"."district_announcement_content" "dac"
             JOIN "public"."fishing_reports" "fr" ON (("dac"."report_id" = "fr"."id")))
        )
 SELECT "d"."id" AS "district_id",
    "d"."name" AS "district_name",
    "d"."sort_order",
    "rdc"."date_issued" AS "latest_date_issued",
    "rdc"."time_issued" AS "latest_time_issued",
    "rdc"."announcement_number" AS "latest_announcement_number"
   FROM ("public"."districts" "d"
     LEFT JOIN "ranked_district_content" "rdc" ON ((("d"."id" = "rdc"."district_id") AND ("rdc"."rn" = 1))))
  ORDER BY "d"."sort_order";


ALTER TABLE "public"."view_district_latest_announcement_info" OWNER TO "postgres";


ALTER TABLE ONLY "public"."escapement" ALTER COLUMN "id" SET DEFAULT "nextval"('"public"."escapement_id_seq"'::"regclass");



ALTER TABLE ONLY "public"."in_season_harvest" ALTER COLUMN "id" SET DEFAULT "nextval"('"public"."in_season_harvest_id_seq"'::"regclass");



ALTER TABLE ONLY "public"."total_run" ALTER COLUMN "id" SET DEFAULT "nextval"('"public"."total_run_id_seq"'::"regclass");



ALTER TABLE ONLY "public"."district_announcement_content"
    ADD CONSTRAINT "district_announcement_content_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."districts"
    ADD CONSTRAINT "districts_name_key" UNIQUE ("name");



ALTER TABLE ONLY "public"."districts"
    ADD CONSTRAINT "districts_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."drift_fleet_status"
    ADD CONSTRAINT "drift_fleet_status_pkey" PRIMARY KEY ("district_id");



ALTER TABLE ONLY "public"."escapement"
    ADD CONSTRAINT "escapement_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."fishing_reports"
    ADD CONSTRAINT "fishing_reports_pdf_url_key" UNIQUE ("pdf_url");



ALTER TABLE ONLY "public"."fishing_reports"
    ADD CONSTRAINT "fishing_reports_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."in_season_harvest"
    ADD CONSTRAINT "in_season_harvest_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."marine_forecast_advisories"
    ADD CONSTRAINT "marine_forecast_advisories_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."marine_forecast_periods"
    ADD CONSTRAINT "marine_forecast_periods_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."marine_forecasts"
    ADD CONSTRAINT "marine_forecasts_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."port_moller_catch_indices"
    ADD CONSTRAINT "port_moller_catch_indices_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."port_moller_catch_indices"
    ADD CONSTRAINT "port_moller_catch_indices_report_date_station_code_key" UNIQUE ("report_date", "station_code");



ALTER TABLE ONLY "public"."port_moller_daily_summaries"
    ADD CONSTRAINT "port_moller_daily_summaries_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."port_moller_daily_summaries"
    ADD CONSTRAINT "port_moller_daily_summaries_report_date_key" UNIQUE ("report_date");



ALTER TABLE ONLY "public"."port_moller_fish_counts"
    ADD CONSTRAINT "port_moller_fish_counts_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."port_moller_reports"
    ADD CONSTRAINT "port_moller_reports_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."port_moller_stock_composition"
    ADD CONSTRAINT "port_moller_stock_composition_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."report_officials"
    ADD CONSTRAINT "report_officials_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."report_processing"
    ADD CONSTRAINT "report_processing_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."sockeye_per_drift_delivery"
    ADD CONSTRAINT "sockeye_per_drift_delivery_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."total_run"
    ADD CONSTRAINT "total_run_pkey" PRIMARY KEY ("id");



ALTER TABLE ONLY "public"."sockeye_per_drift_delivery"
    ADD CONSTRAINT "unique_report_date_for_district" UNIQUE ("report_date", "district_id");



ALTER TABLE ONLY "public"."port_moller_fish_counts"
    ADD CONSTRAINT "uq_pm_fish_counts_report_id" UNIQUE ("port_moller_report_id");



ALTER TABLE ONLY "public"."port_moller_reports"
    ADD CONSTRAINT "uq_pm_report_id" UNIQUE ("report_id");



ALTER TABLE ONLY "public"."port_moller_stock_composition"
    ADD CONSTRAINT "uq_pm_stock_comp_report_group" UNIQUE ("port_moller_report_id", "reporting_group");



ALTER TABLE ONLY "public"."district_announcement_content"
    ADD CONSTRAINT "uq_report_district" UNIQUE ("report_id", "district_id");



ALTER TABLE ONLY "public"."report_processing"
    ADD CONSTRAINT "uq_report_processing_pdf_url" UNIQUE ("pdf_url");



CREATE INDEX "idx_escapement_species" ON "public"."escapement" USING "btree" ("species_desc");



CREATE INDEX "idx_escapement_stream_date" ON "public"."escapement" USING "btree" ("stream_name", "count_date");



CREATE INDEX "idx_escapement_year" ON "public"."escapement" USING "btree" ("count_year");



CREATE INDEX "idx_fishing_reports_date" ON "public"."fishing_reports" USING "btree" ("date_issued");



CREATE INDEX "idx_fishing_reports_type" ON "public"."fishing_reports" USING "btree" ("report_type");



CREATE INDEX "idx_in_season_district" ON "public"."in_season_harvest" USING "btree" ("district_name");



CREATE INDEX "idx_in_season_species" ON "public"."in_season_harvest" USING "btree" ("species_desc");



CREATE INDEX "idx_in_season_year" ON "public"."in_season_harvest" USING "btree" ("catch_year");



CREATE INDEX "idx_marine_forecast_advisories_forecast_id" ON "public"."marine_forecast_advisories" USING "btree" ("forecast_id");



CREATE INDEX "idx_marine_forecast_periods_forecast_id" ON "public"."marine_forecast_periods" USING "btree" ("forecast_id");



CREATE INDEX "idx_marine_forecasts_fetched_at" ON "public"."marine_forecasts" USING "btree" ("fetched_at" DESC);



CREATE INDEX "idx_marine_forecasts_zone_id" ON "public"."marine_forecasts" USING "btree" ("zone_id");



CREATE INDEX "idx_pmci_date" ON "public"."port_moller_catch_indices" USING "btree" ("report_date");



CREATE INDEX "idx_pmci_station" ON "public"."port_moller_catch_indices" USING "btree" ("station_code");



CREATE INDEX "idx_pmds_report_date" ON "public"."port_moller_daily_summaries" USING "btree" ("report_date");



CREATE INDEX "idx_total_run_district" ON "public"."total_run" USING "btree" ("district");



CREATE OR REPLACE TRIGGER "set_timestamp" BEFORE UPDATE ON "public"."fishing_reports" FOR EACH ROW EXECUTE FUNCTION "public"."trigger_set_timestamp"();



CREATE OR REPLACE TRIGGER "set_timestamp_district_announcement_content" BEFORE UPDATE ON "public"."district_announcement_content" FOR EACH ROW EXECUTE FUNCTION "public"."trigger_set_timestamp"();



CREATE OR REPLACE TRIGGER "set_timestamp_drift_fleet_status" BEFORE UPDATE ON "public"."drift_fleet_status" FOR EACH ROW EXECUTE FUNCTION "public"."trigger_set_scraped_timestamp"();



CREATE OR REPLACE TRIGGER "set_timestamp_port_moller_catch_indices" BEFORE UPDATE ON "public"."port_moller_catch_indices" FOR EACH ROW EXECUTE FUNCTION "public"."trigger_set_timestamp"();



CREATE OR REPLACE TRIGGER "set_timestamp_port_moller_daily_summaries" BEFORE UPDATE ON "public"."port_moller_daily_summaries" FOR EACH ROW EXECUTE FUNCTION "public"."trigger_set_timestamp"();



CREATE OR REPLACE TRIGGER "set_timestamp_port_moller_reports" BEFORE UPDATE ON "public"."port_moller_reports" FOR EACH ROW EXECUTE FUNCTION "public"."trigger_set_timestamp"();



ALTER TABLE ONLY "public"."district_announcement_content"
    ADD CONSTRAINT "district_announcement_content_district_id_fkey" FOREIGN KEY ("district_id") REFERENCES "public"."districts"("id") ON DELETE RESTRICT;



ALTER TABLE ONLY "public"."district_announcement_content"
    ADD CONSTRAINT "district_announcement_content_report_id_fkey" FOREIGN KEY ("report_id") REFERENCES "public"."fishing_reports"("id") ON DELETE CASCADE;



ALTER TABLE ONLY "public"."drift_fleet_status"
    ADD CONSTRAINT "drift_fleet_status_district_id_fkey" FOREIGN KEY ("district_id") REFERENCES "public"."districts"("id") ON DELETE RESTRICT;



ALTER TABLE ONLY "public"."marine_forecast_advisories"
    ADD CONSTRAINT "marine_forecast_advisories_forecast_id_fkey" FOREIGN KEY ("forecast_id") REFERENCES "public"."marine_forecasts"("id") ON DELETE CASCADE;



ALTER TABLE ONLY "public"."marine_forecast_periods"
    ADD CONSTRAINT "marine_forecast_periods_forecast_id_fkey" FOREIGN KEY ("forecast_id") REFERENCES "public"."marine_forecasts"("id") ON DELETE CASCADE;



ALTER TABLE ONLY "public"."port_moller_fish_counts"
    ADD CONSTRAINT "port_moller_fish_counts_port_moller_report_id_fkey" FOREIGN KEY ("port_moller_report_id") REFERENCES "public"."port_moller_reports"("id") ON DELETE CASCADE;



ALTER TABLE ONLY "public"."port_moller_reports"
    ADD CONSTRAINT "port_moller_reports_report_id_fkey" FOREIGN KEY ("report_id") REFERENCES "public"."fishing_reports"("id") ON DELETE CASCADE;



ALTER TABLE ONLY "public"."port_moller_stock_composition"
    ADD CONSTRAINT "port_moller_stock_composition_port_moller_report_id_fkey" FOREIGN KEY ("port_moller_report_id") REFERENCES "public"."port_moller_reports"("id") ON DELETE CASCADE;



ALTER TABLE ONLY "public"."report_officials"
    ADD CONSTRAINT "report_officials_report_id_fkey" FOREIGN KEY ("report_id") REFERENCES "public"."fishing_reports"("id") ON DELETE CASCADE;



ALTER TABLE ONLY "public"."sockeye_per_drift_delivery"
    ADD CONSTRAINT "sockeye_per_drift_delivery_district_id_fkey" FOREIGN KEY ("district_id") REFERENCES "public"."districts"("id") ON DELETE CASCADE;



CREATE POLICY "Allow anonymous read access to drift_fleet_status" ON "public"."drift_fleet_status" FOR SELECT TO "anon" USING (true);



CREATE POLICY "Allow public read" ON "public"."district_announcement_content" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."districts" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."drift_fleet_status" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."escapement" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."fishing_reports" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."in_season_harvest" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."marine_forecast_advisories" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."marine_forecast_periods" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."marine_forecasts" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."port_moller_fish_counts" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."port_moller_reports" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."port_moller_stock_composition" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."report_officials" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."report_processing" FOR SELECT USING (true);



CREATE POLICY "Allow public read" ON "public"."total_run" FOR SELECT USING (true);



CREATE POLICY "Allow public read access to sockeye per delivery" ON "public"."sockeye_per_drift_delivery" FOR SELECT USING (true);



ALTER TABLE "public"."sockeye_per_drift_delivery" ENABLE ROW LEVEL SECURITY;


GRANT USAGE ON SCHEMA "public" TO "postgres";
GRANT USAGE ON SCHEMA "public" TO "anon";
GRANT USAGE ON SCHEMA "public" TO "authenticated";
GRANT USAGE ON SCHEMA "public" TO "service_role";



GRANT ALL ON FUNCTION "public"."trigger_set_scraped_timestamp"() TO "anon";
GRANT ALL ON FUNCTION "public"."trigger_set_scraped_timestamp"() TO "authenticated";
GRANT ALL ON FUNCTION "public"."trigger_set_scraped_timestamp"() TO "service_role";



GRANT ALL ON FUNCTION "public"."trigger_set_timestamp"() TO "anon";
GRANT ALL ON FUNCTION "public"."trigger_set_timestamp"() TO "authenticated";
GRANT ALL ON FUNCTION "public"."trigger_set_timestamp"() TO "service_role";



GRANT ALL ON TABLE "public"."district_announcement_content" TO "anon";
GRANT ALL ON TABLE "public"."district_announcement_content" TO "authenticated";
GRANT ALL ON TABLE "public"."district_announcement_content" TO "service_role";



GRANT ALL ON TABLE "public"."districts" TO "anon";
GRANT ALL ON TABLE "public"."districts" TO "authenticated";
GRANT ALL ON TABLE "public"."districts" TO "service_role";



GRANT ALL ON TABLE "public"."drift_fleet_status" TO "anon";
GRANT ALL ON TABLE "public"."drift_fleet_status" TO "authenticated";
GRANT ALL ON TABLE "public"."drift_fleet_status" TO "service_role";



GRANT ALL ON TABLE "public"."escapement" TO "anon";
GRANT ALL ON TABLE "public"."escapement" TO "authenticated";
GRANT ALL ON TABLE "public"."escapement" TO "service_role";



GRANT ALL ON SEQUENCE "public"."escapement_id_seq" TO "anon";
GRANT ALL ON SEQUENCE "public"."escapement_id_seq" TO "authenticated";
GRANT ALL ON SEQUENCE "public"."escapement_id_seq" TO "service_role";



GRANT ALL ON TABLE "public"."fishing_reports" TO "anon";
GRANT ALL ON TABLE "public"."fishing_reports" TO "authenticated";
GRANT ALL ON TABLE "public"."fishing_reports" TO "service_role";



GRANT ALL ON TABLE "public"."in_season_harvest" TO "anon";
GRANT ALL ON TABLE "public"."in_season_harvest" TO "authenticated";
GRANT ALL ON TABLE "public"."in_season_harvest" TO "service_role";



GRANT ALL ON SEQUENCE "public"."in_season_harvest_id_seq" TO "anon";
GRANT ALL ON SEQUENCE "public"."in_season_harvest_id_seq" TO "authenticated";
GRANT ALL ON SEQUENCE "public"."in_season_harvest_id_seq" TO "service_role";



GRANT ALL ON TABLE "public"."marine_forecast_advisories" TO "anon";
GRANT ALL ON TABLE "public"."marine_forecast_advisories" TO "authenticated";
GRANT ALL ON TABLE "public"."marine_forecast_advisories" TO "service_role";



GRANT ALL ON TABLE "public"."marine_forecast_periods" TO "anon";
GRANT ALL ON TABLE "public"."marine_forecast_periods" TO "authenticated";
GRANT ALL ON TABLE "public"."marine_forecast_periods" TO "service_role";



GRANT ALL ON TABLE "public"."marine_forecasts" TO "anon";
GRANT ALL ON TABLE "public"."marine_forecasts" TO "authenticated";
GRANT ALL ON TABLE "public"."marine_forecasts" TO "service_role";



GRANT ALL ON TABLE "public"."port_moller_catch_indices" TO "anon";
GRANT ALL ON TABLE "public"."port_moller_catch_indices" TO "authenticated";
GRANT ALL ON TABLE "public"."port_moller_catch_indices" TO "service_role";



GRANT ALL ON TABLE "public"."port_moller_daily_summaries" TO "anon";
GRANT ALL ON TABLE "public"."port_moller_daily_summaries" TO "authenticated";
GRANT ALL ON TABLE "public"."port_moller_daily_summaries" TO "service_role";



GRANT ALL ON TABLE "public"."port_moller_fish_counts" TO "anon";
GRANT ALL ON TABLE "public"."port_moller_fish_counts" TO "authenticated";
GRANT ALL ON TABLE "public"."port_moller_fish_counts" TO "service_role";



GRANT ALL ON TABLE "public"."port_moller_reports" TO "anon";
GRANT ALL ON TABLE "public"."port_moller_reports" TO "authenticated";
GRANT ALL ON TABLE "public"."port_moller_reports" TO "service_role";



GRANT ALL ON TABLE "public"."port_moller_stock_composition" TO "anon";
GRANT ALL ON TABLE "public"."port_moller_stock_composition" TO "authenticated";
GRANT ALL ON TABLE "public"."port_moller_stock_composition" TO "service_role";



GRANT ALL ON TABLE "public"."report_officials" TO "anon";
GRANT ALL ON TABLE "public"."report_officials" TO "authenticated";
GRANT ALL ON TABLE "public"."report_officials" TO "service_role";



GRANT ALL ON TABLE "public"."report_processing" TO "anon";
GRANT ALL ON TABLE "public"."report_processing" TO "authenticated";
GRANT ALL ON TABLE "public"."report_processing" TO "service_role";



GRANT ALL ON TABLE "public"."sockeye_per_drift_delivery" TO "anon";
GRANT ALL ON TABLE "public"."sockeye_per_drift_delivery" TO "authenticated";
GRANT ALL ON TABLE "public"."sockeye_per_drift_delivery" TO "service_role";



GRANT ALL ON SEQUENCE "public"."sockeye_per_drift_delivery_id_seq" TO "anon";
GRANT ALL ON SEQUENCE "public"."sockeye_per_drift_delivery_id_seq" TO "authenticated";
GRANT ALL ON SEQUENCE "public"."sockeye_per_drift_delivery_id_seq" TO "service_role";



GRANT ALL ON TABLE "public"."total_run" TO "anon";
GRANT ALL ON TABLE "public"."total_run" TO "authenticated";
GRANT ALL ON TABLE "public"."total_run" TO "service_role";



GRANT ALL ON SEQUENCE "public"."total_run_id_seq" TO "anon";
GRANT ALL ON SEQUENCE "public"."total_run_id_seq" TO "authenticated";
GRANT ALL ON SEQUENCE "public"."total_run_id_seq" TO "service_role";



GRANT ALL ON TABLE "public"."view_district_latest_announcement_info" TO "anon";
GRANT ALL ON TABLE "public"."view_district_latest_announcement_info" TO "authenticated";
GRANT ALL ON TABLE "public"."view_district_latest_announcement_info" TO "service_role";



ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON SEQUENCES  TO "postgres";
ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON SEQUENCES  TO "anon";
ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON SEQUENCES  TO "authenticated";
ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON SEQUENCES  TO "service_role";






ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON FUNCTIONS  TO "postgres";
ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON FUNCTIONS  TO "anon";
ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON FUNCTIONS  TO "authenticated";
ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON FUNCTIONS  TO "service_role";






ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON TABLES  TO "postgres";
ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON TABLES  TO "anon";
ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON TABLES  TO "authenticated";
ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON TABLES  TO "service_role";






RESET ALL;
