package providers

import "time"

type ProviderError struct {
	RetryAfter time.Duration
	Code    string
	Message string
}

func (e ProviderError) Error() string {
	return e.Message
}

func NewProviderError(code string, message string) ProviderError {
	return ProviderError{Code: code, Message: message}
}
