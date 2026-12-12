import "server-only";

import { cache } from "react";
import { getCurrentIdentity } from "./auth";

export const getServerIdentity = cache(getCurrentIdentity);
