local Config = require(script.Parent.Config)
local Util = {}
function Util.speed()
	return Config.get("speed")
end
return Util
