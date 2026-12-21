-- Google Ads performance per campaign per day.
CREATE TABLE mart_campaign_daily AS
SELECT
    date,
    campaign_id,
    campaign_name,
    channel_type,
    impressions,
    clicks,
    spend,
    conversions,
    conversion_value,
    CASE WHEN impressions > 0 THEN 1.0 * clicks / impressions END AS ctr,
    CASE WHEN clicks > 0 THEN spend / clicks END AS cpc,
    CASE WHEN conversions > 0 THEN spend / conversions END AS cpa,
    CASE WHEN spend > 0 THEN conversion_value / spend END AS roas
FROM stg_ad_campaigns
