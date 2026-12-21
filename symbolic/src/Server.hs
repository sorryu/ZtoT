-- | 내부 REST 엔드포인트. 오류 본문은 compute와 같은 꼴 @{"error": {"code", "message"}}@.
module Server
  ( app,
    parseAddr,
    maxBodyBytes,
  )
where

import Data.Aeson
import Data.ByteString qualified as BS
import Data.Text (Text)
import Data.Text qualified as T
import Expr (Expr)
import Json ()
import Network.HTTP.Types
import Network.Wai
import Text.Read (readMaybe)

-- | 요청 본문 상한(바이트). compute가 식을 500자·노드 200개로 제한하므로 충분히 크다.
maxBodyBytes :: Int
maxBodyBytes = 1024 * 1024

app :: Application
app req respond = case (requestMethod req, pathInfo req) of
  (m, ["internal", "health"])
    | m == methodGet -> respond (json status200 (object ["status" .= ("ok" :: Text)]))
    | otherwise -> respond notAllowed
  (m, ["internal", "v1", "echo"])
    | m == methodPost -> withExpr req respond (respond . json status200 . toJSON)
    | otherwise -> respond notAllowed
  _ -> respond (apiError status404 "not-found" "없는 경로입니다.")

-- | 본문을 식 트리로 읽어 넘긴다. 너무 크면 413, 스키마 밖이면 400.
withExpr :: Request -> (Response -> IO ResponseReceived) -> (Expr -> IO ResponseReceived) -> IO ResponseReceived
withExpr req respond k = do
  body <- readBody req
  case body of
    Nothing -> respond (apiError status413 "too-large" "요청 본문이 너무 큽니다.")
    Just b -> case eitherDecodeStrict' b of
      Left err -> respond (apiError status400 "invalid-expr" ("식 트리가 올바르지 않습니다: " <> T.pack err))
      Right e -> k e

-- | 상한을 넘으면 'Nothing'.
readBody :: Request -> IO (Maybe BS.ByteString)
readBody req = go 0 []
  where
    go n acc = do
      chunk <- getRequestBodyChunk req
      if BS.null chunk
        then pure (Just (BS.concat (reverse acc)))
        else
          let n' = n + BS.length chunk
           in if n' > maxBodyBytes then pure Nothing else go n' (chunk : acc)

json :: Status -> Value -> Response
json st v = responseLBS st [(hContentType, "application/json")] (encode v)

apiError :: Status -> Text -> Text -> Response
apiError st code msg = json st (object ["error" .= object ["code" .= code, "message" .= msg]])

notAllowed :: Response
notAllowed = apiError status405 "method-not-allowed" "허용되지 않은 메서드입니다."

-- | @host:port@ 꼴의 주소를 나눈다. 포트는 1~65535.
parseAddr :: String -> Maybe (String, Int)
parseAddr s = case break (== ':') (reverse s) of
  (rp, ':' : rh) | not (null rh) -> do
    port <- readMaybe (reverse rp)
    if port >= 1 && port <= 65535 then Just (reverse rh, port) else Nothing
  _ -> Nothing
