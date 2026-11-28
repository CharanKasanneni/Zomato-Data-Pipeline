-- Review insights for each restaurant and topic.
-- The model joins the enriched reviews with the staging reviews and the restaurant dimension.
-- An enriched review without a staging review is not counted.

with enriched as (
    select
        e.review_id,
        e.sentiment,
        e.sentiment_score,
        e.topic,
        r.restaurant_id,
        r.review_rating
    from {{ source('ai', 'review_enriched') }} as e
    inner join {{ ref('stg_reviews') }} as r
        on e.review_id = r.review_id
)

select
    cast(e.restaurant_id as varchar) || '|' || e.topic as restaurant_topic_key,
    e.restaurant_id,
    d.restaurant_name,
    d.city,
    e.topic,
    count(*) as review_count,
    count(*) filter (where e.sentiment = 'positive') as positive_count,
    count(*) filter (where e.sentiment = 'negative') as negative_count,
    count(*) filter (where e.sentiment = 'neutral') as neutral_count,
    avg(e.sentiment_score) as avg_sentiment_score,
    avg(e.review_rating) as avg_review_rating
from enriched as e
left join {{ ref('dim_restaurants') }} as d
    on e.restaurant_id = d.restaurant_id
group by e.restaurant_id, d.restaurant_name, d.city, e.topic
