-- KEYS[1]: sorted set; ARGV: limit, window ms, unique admission-attempt ID.
-- Return [allowed, count, retry_after_ms]. Use unique ID for every decision.
local limit, w, member = tonumber(ARGV[1]), tonumber(ARGV[2]), ARGV[3]
if not limit or limit < 1 or limit ~= math.floor(limit) or
   not w or w < 1 or w ~= math.floor(w) or not member or member == "" then
  return redis.error_reply("invalid policy or member")
end
local t = redis.call("TIME")
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
-- Refuse backward clock relative to newest accepted timestamp.
local latest = redis.call("ZREVRANGE", KEYS[1], 0, 0, "WITHSCORES")
if #latest > 0 and tonumber(latest[2]) > now then
  return redis.error_reply("clock moved backward")
end
redis.call("ZREMRANGEBYSCORE", KEYS[1], "-inf", now - w)
local n = redis.call("ZCARD", KEYS[1])
if redis.call("ZSCORE", KEYS[1], member) then
  return redis.error_reply("duplicate admission ID; outcome ambiguous")
end
if n >= limit then
  -- If policy was reduced, several entries may need to expire.
  local rank = n - limit
  local release = redis.call("ZRANGE", KEYS[1], rank, rank, "WITHSCORES")
  return {0, n, math.max(0, tonumber(release[2]) + w - now)}
end
redis.call("ZADD", KEYS[1], now, member)
redis.call("PEXPIRE", KEYS[1], w)
return {1, n+1, 0}
