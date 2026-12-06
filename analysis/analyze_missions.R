# analyze_missions.R
# --------------------
# Summarizes and visualizes data from the Mission Controller's SQLite
# database. Matches the architecture doc's "Data Analysis: R Studio" entry.
#
# *** NOT EXECUTED/TESTED IN THIS SESSION *** -- R isn't available in the
# sandbox this was written in, and there was no internet access to install
# it either. The RSQLite/DBI calls and dplyr/ggplot2 syntax below are
# written the standard, well-established way these packages are normally
# used, but please run this yourself and check the output before relying
# on it -- treat it as an untested first draft, same as the Android/DJI
# code.
#
# Install dependencies (one-time):
#   install.packages(c("DBI", "RSQLite", "dplyr", "ggplot2", "jsonlite", "lubridate"))
#
# Usage:
#   Rscript analyze_missions.R /path/to/mission_controller.db ./plots/

suppressPackageStartupMessages({
  library(DBI)
  library(RSQLite)
  library(dplyr)
  library(ggplot2)
  library(jsonlite)
  library(lubridate)
})

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2) {
  stop("Usage: Rscript analyze_missions.R <path_to_db> <output_plot_directory>")
}
db_path <- args[1]
plot_dir <- args[2]
dir.create(plot_dir, showWarnings = FALSE, recursive = TRUE)

con <- dbConnect(RSQLite::SQLite(), dbname = db_path)

detections <- dbReadTable(con, "detections") %>%
  mutate(
    detection_timestamp = ymd_hms(detection_timestamp),
    triggered_mission = as.logical(triggered_mission)
  )

missions <- dbReadTable(con, "missions") %>%
  mutate(
    created_at = ymd_hms(created_at),
    dispatched_at = ymd_hms(dispatched_at),
    completed_at = ymd_hms(completed_at)
  )

telemetry <- dbReadTable(con, "telemetry") %>%
  mutate(received_at = ymd_hms(received_at))

dbDisconnect(con)

# ---------------------------------------------------------------------------
# Summary statistics
# ---------------------------------------------------------------------------

cat("=== Detection summary ===\n")
cat(sprintf("Total detections: %d\n", nrow(detections)))
cat(sprintf("Detections that triggered a mission: %d (%.1f%%)\n",
            sum(detections$triggered_mission),
            100 * mean(detections$triggered_mission)))
cat(sprintf("Mean confidence: %.3f | Median confidence: %.3f\n",
            mean(detections$max_confidence), median(detections$max_confidence)))

cat("\n=== Mission summary ===\n")
mission_status_counts <- missions %>% count(status, name = "count")
print(mission_status_counts)

completed_missions <- missions %>% filter(status == "completed", !is.na(dispatched_at), !is.na(completed_at))
if (nrow(completed_missions) > 0) {
  completed_missions <- completed_missions %>%
    mutate(actual_duration_s = as.numeric(difftime(completed_at, dispatched_at, units = "secs")))
  cat(sprintf("Mean actual mission duration: %.1fs (estimated: %.1fs)\n",
              mean(completed_missions$actual_duration_s),
              mean(completed_missions$estimated_duration_s)))
}

# ---------------------------------------------------------------------------
# Plots
# ---------------------------------------------------------------------------

# 1. Detection confidence distribution, colored by whether it triggered a mission
p1 <- ggplot(detections, aes(x = max_confidence, fill = triggered_mission)) +
  geom_histogram(binwidth = 0.05, boundary = 0) +
  labs(title = "Detection Confidence Distribution",
       x = "Max Confidence", y = "Count", fill = "Triggered Mission") +
  theme_minimal()
ggsave(file.path(plot_dir, "detection_confidence_distribution.png"), p1, width = 7, height = 5)

# 2. Detections over time (daily count)
detections_by_day <- detections %>%
  mutate(day = as.Date(detection_timestamp)) %>%
  count(day)
p2 <- ggplot(detections_by_day, aes(x = day, y = n)) +
  geom_col() +
  labs(title = "Detections Per Day", x = "Date", y = "Detections") +
  theme_minimal()
ggsave(file.path(plot_dir, "detections_per_day.png"), p2, width = 7, height = 5)

# 3. Mission outcomes breakdown
p3 <- ggplot(mission_status_counts, aes(x = status, y = count, fill = status)) +
  geom_col() +
  labs(title = "Mission Outcomes", x = "Status", y = "Count") +
  theme_minimal() +
  theme(legend.position = "none")
ggsave(file.path(plot_dir, "mission_outcomes.png"), p3, width = 7, height = 5)

cat(sprintf("\nPlots written to: %s\n", normalizePath(plot_dir)))
