import json


class CacheManager:

    def __init__(self, redis_client):
        self.redis = redis_client

    def get(self, key):
        """Get value from cache"""
        data = self.redis.get(key)
        return json.loads(data) if data else None

    def set(self, key, value, ttl=300, tags=None):
        """Set value in cache with optional tags for group invalidation."""

        self.redis.setex(key, ttl, json.dumps(value))

        if tags:
            for tag in tags:
                self.redis.sadd(f"cache_tag:{tag}", key)
                self.redis.expire(f"cache_tag:{tag}", ttl + 60)

    def invalidate_by_tag(self, tag):
        """Invalidate all cache entries with a specific tag"""

        tag_key = f"cache_tag:{tag}"
        keys = self.redis.smembers(tag_key)

        if keys:
            self.redis.delete(*keys, tag_key)

        return len(keys)
