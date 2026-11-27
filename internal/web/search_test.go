package web

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type searchRepository struct {
	memoryRepository
	term string
}

func (r *searchRepository) SearchMessages(_ context.Context, term string) ([]string, error) {
	r.term = term
	return []string{"<b>Чай & кофе</b>"}, nil
}

func TestSearchUsesLiteralQueryAndEscapesResults(t *testing.T) {
	repo := &searchRepository{}
	router := testRouter(t, repo, io.Discard)
	term := "  Чай & кофе  "
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/search?q="+url.QueryEscape(term), nil))
	if response.Code != http.StatusOK {
		t.Fatalf("status = %d, want 200", response.Code)
	}
	if repo.term != strings.TrimSpace(term) {
		t.Fatalf("query = %q, want %q", repo.term, strings.TrimSpace(term))
	}
	if !strings.Contains(response.Body.String(), "&lt;b&gt;Чай &amp; кофе&lt;/b&gt;") {
		t.Fatal("search result was not rendered as escaped text")
	}
}

func TestSearchRejectsInvalidQueriesWithoutCallingRepository(t *testing.T) {
	repo := &searchRepository{}
	router := testRouter(t, repo, io.Discard)
	for _, path := range []string{"/search", "/search?q=a&q=b", "/search?q=" + strings.Repeat("a", 201)} {
		response := httptest.NewRecorder()
		router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusBadRequest || repo.term != "" {
			t.Fatalf("status = %d and query = %q, want 400 without a repository call", response.Code, repo.term)
		}
	}
}
