local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Knit = require(ReplicatedStorage.Packages.Knit)
local buy = ReplicatedStorage:WaitForChild("Remotes"):WaitForChild("BuyItem")
local ShopService = Knit.GetService("ShopService")

buy:FireServer("sword")
