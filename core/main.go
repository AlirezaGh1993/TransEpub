package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"runtime"
	"runtime/debug"
)

func withCORS(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Access-Control-Allow-Origin", "*")
		w.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
		w.Header().Set("Access-Control-Allow-Headers", "Content-Type")
		if r.Method == http.MethodOptions {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		next(w, r)
	}
}

func main() {
	mux := http.NewServeMux()

	mux.HandleFunc("/health", withCORS(func(w http.ResponseWriter, r *http.Request) {
		json.NewEncoder(w).Encode(map[string]string{"status": "ok", "engine": "golang"})
	}))

	mux.HandleFunc("/scan-folder", withCORS(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			FolderPath string `json:"folder_path"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		json.NewEncoder(w).Encode(ScanFolderForEpubs(req.FolderPath))
	}))

	mux.HandleFunc("/validate-chapter", withCORS(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Content string `json:"content"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		json.NewEncoder(w).Encode(ValidateChapterText(req.Content))
	}))

	mux.HandleFunc("/find-cover", withCORS(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			EpubPath string `json:"epub_path"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		json.NewEncoder(w).Encode(FindEpubCover(req.EpubPath))
	}))

	mux.HandleFunc("/prepare-chapter", withCORS(func(w http.ResponseWriter, r *http.Request) {
		var req PrepareRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		json.NewEncoder(w).Encode(PrepareChapter(req))
	}))

	mux.HandleFunc("/split-adaptive", withCORS(func(w http.ResponseWriter, r *http.Request) {
		var req SplitRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		segments := SplitChapterIntoSegments(req.HTML, req.MaxLimit)
		json.NewEncoder(w).Encode(SplitResponse{Success: true, Segments: segments})
	}))

	mux.HandleFunc("/audit-live", withCORS(func(w http.ResponseWriter, r *http.Request) {
		var req AuditLiveRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		json.NewEncoder(w).Encode(AuditLive(req))
	}))

	mux.HandleFunc("/clean-for-save", withCORS(func(w http.ResponseWriter, r *http.Request) {
		var req CleanSaveRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		json.NewEncoder(w).Encode(CleanForSave(req))
	}))

	// [جدید]: آزادسازی فوری رم به سیستم‌عامل بین کتاب‌ها
	mux.HandleFunc("/gc", withCORS(func(w http.ResponseWriter, r *http.Request) {
		runtime.GC()
		debug.FreeOSMemory()
		json.NewEncoder(w).Encode(map[string]string{"status": "freed"})
	}))

	addr := "127.0.0.1:5455"
	fmt.Printf("[Go Engine] موتور پرسرعت Go (نسخه ماژولار و ضد نشت رم) روی http://%s فعال شد\n", addr)
	if err := http.ListenAndServe(addr, mux); err != nil {
		fmt.Printf("[Go Engine Error]: %v\n", err)
	}
}