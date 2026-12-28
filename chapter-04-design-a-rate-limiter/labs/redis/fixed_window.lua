-- KEYS[1]: state key per scope (hash), ARGV[1]: integer limit, ARGV[2]: window ms.
-- Time authority: this Redis primary. Return [allowed, count, retry_after_ms].
local limit, w = tonumber(ARGV[1]), tonumber(ARGV[2])
if not limit or limit < 1 or limit ~= math.floor(limit) or
   not w or w < 1 or w ~= math.floor(w) then
  return redis.error_reply("invalid policy")
end
local t = redis.call("TIME")
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local id = math.floor(now / w)
local fields = redis.call("HMGET", KEYS[1], "id", "count")
local old = tonumber(fields[1])
local c = tonumber(fields[2]) or 0
if old and id < old then return redis.error_reply("clock moved backward across window") end
if old ~= id then c = 0 end
local allowed = 0
if c < limit then c = c + 1; allowed = 1 end
redis.call("HSET", KEYS[1], "id", id, "count", c)
local retry = (id + 1) * w - now
redis.call("PEXPIRE", KEYS[1], retry + w)
return {allowed, c, allowed == 1 and 0 or retry}
