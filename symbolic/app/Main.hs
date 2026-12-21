module Main (main) where

import Data.Maybe (fromMaybe)
import Data.String (fromString)
import Network.Wai.Handler.Warp qualified as Warp
import Server (app, parseAddr)
import System.Environment (lookupEnv)
import System.Exit (die)
import System.IO (hPutStrLn, stderr)

main :: IO ()
main = do
  addr <- fromMaybe "127.0.0.1:8002" <$> lookupEnv "SYMBOLIC_ADDR"
  case parseAddr addr of
    Nothing -> die ("SYMBOLIC_ADDR 형식이 올바르지 않습니다(host:port): " <> addr)
    Just (host, port) -> do
      hPutStrLn stderr ("ztot-symbolic listening on " <> addr)
      let settings = Warp.setHost (fromString host) (Warp.setPort port Warp.defaultSettings)
      Warp.runSettings settings app
