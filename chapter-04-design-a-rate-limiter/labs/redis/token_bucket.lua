-- KEYS[1]: state hash; ARGV: capacity, refill tokens/sec, request cost.
-- Return [allowed, tokens as decimal string, retry_after_ms or -1 if cost>B].
local b, r, cost = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
if not b or not r or not cost or b <= 0 or r <= 0 or cost <= 0 or
   b > 1e12 or r > 1e12 or cost > 1e12 or b/r > 1e9 then
  return redis.error_reply("invalid or excessively large policy")
end
if cost > b then return {0, "not_applicable", -1} end
local t = redis.call("TIME")
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local h = redis.call("HMGET", KEYS[1], "tokens", "last")
local tokens, last = tonumber(h[1]) or b, tonumber(h[2]) or now
if now < last then return redis.error_reply("clock moved backward") end
tokens = math.min(b, tokens + (now-last)*r/1000)
local allowed, retry = 0, 0
if tokens >= cost then
  tokens = tokens-cost
  allowed = 1
else
  retry = math.ceil((cost-tokens)*1000/r)
end
redis.call("HSET", KEYS[1], "tokens", string.format("%.17g", tokens), "last", now)
redis.call("PEXPIRE", KEYS[1], math.ceil(b/r*1000)+1000)
return {allowed, string.format("%.6f", tokens), retry}
