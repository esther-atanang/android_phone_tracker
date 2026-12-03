import redis
import os

class RedisConfig:

    pool = redis.ConnectionPool(
        host=os.getenv("REDIS_HOST", "localhost"),
        port=int(os.getenv("REDIS_PORT", 6379)),
        db=int(os.getenv("REDIS_DB", 0)),
        max_connections=20,  # Adjust based on your worker count
        decode_responses=True,
        socket_connect_timeout=5,  # Fail fast on connection issues
        socket_timeout=5,  # Don't wait forever for responses
        retry_on_timeout=True,  # Automatically retry on timeout
    )


def get_redis():
    """Get Redis client from connection pool"""
    return redis.Redis(connection_pool=RedisConfig.pool)



        # try{
        #   const response = await fetch(`/setup`, {
        #     method: 'POST'
        #   })
        #   if (!response.ok) {
        #     throw new Error(`Setup request failed with status ${response.status}`);
        #   }
        # }catch(err){
        #   console.log("Error encountered", err)
        #   continueButton.disabled = false;
        #   continueButton.removeAttribute("aria-busy");
        #   continueLabel.textContent = "Continue";
        #   continueArrow.hidden = false;
        #   continueSpinner.hidden = true;
        #   deviceCheckPending = false;
        # }