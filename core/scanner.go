package main

import (
	"os"
	"path/filepath"
	"strings"
	"time"
)

type SkippedPair struct {
	Source string `json:"source"`
	Output string `json:"output"`
}

type ScanResult struct {
	Success           bool          `json:"success"`
	Folder            string        `json:"folder"`
	ToQueue           []string      `json:"to_queue"`
	SkippedPairs      []SkippedPair `json:"skipped_pairs"`
	AlreadyTranslated int           `json:"already_translated"`
	DurationMs        int64         `json:"duration_ms"`
	Error             string        `json:"error,omitempty"`
}

// ScanFolderForEpubs پیمایش بازگشتی و هم‌روند بدون درگیر کردن مفسر پایتون
func ScanFolderForEpubs(folderPath string) ScanResult {
	start := time.Now()
	var allEpubs []string

	err := filepath.WalkDir(folderPath, func(path string, d os.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if !d.IsDir() && strings.EqualFold(filepath.Ext(path), ".epub") {
			allEpubs = append(allEpubs, path)
		}
		return nil
	})

	if err != nil {
		return ScanResult{Success: false, Error: err.Error()}
	}

	var toQueue []string
	var skipped []SkippedPair

	// ایندکس‌گذاری سریع فایل‌های پوشه‌ها برای جستجوی O(1)
	dirFilesMap := make(map[string]map[string]string)

	for _, p := range allEpubs {
		dir := filepath.Dir(p)
		base := filepath.Base(p)
		ext := filepath.Ext(base)
		stem := base[:len(base)-len(ext)]

		if strings.HasSuffix(strings.ToLower(stem), "_fa") {
			continue
		}

		if _, exists := dirFilesMap[dir]; !exists {
			dirFilesMap[dir] = make(map[string]string)
			entries, _ := os.ReadDir(dir)
			for _, e := range entries {
				dirFilesMap[dir][strings.ToLower(e.Name())] = filepath.Join(dir, e.Name())
			}
		}

		targetFaName := strings.ToLower(stem + "_fa.epub")
		if faPath, found := dirFilesMap[dir][targetFaName]; found {
			skipped = append(skipped, SkippedPair{
				Source: p,
				Output: faPath,
			})
		} else {
			toQueue = append(toQueue, p)
		}
	}

	return ScanResult{
		Success:           true,
		Folder:            folderPath,
		ToQueue:           toQueue,
		SkippedPairs:      skipped,
		AlreadyTranslated: len(skipped),
		DurationMs:        time.Since(start).Milliseconds(),
	}
}
