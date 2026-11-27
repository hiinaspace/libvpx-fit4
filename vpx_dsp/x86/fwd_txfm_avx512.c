/*
 *  Copyright (c) 2012 The WebM project authors. All Rights Reserved.
 *
 *  Use of this source code is governed by a BSD-style license
 *  that can be found in the LICENSE file in the root of the source
 *  tree. An additional intellectual property rights grant can be found
 *  in the file PATENTS.  All contributing project authors may
 *  be found in the AUTHORS file in the root of the source tree.
 */

#include <immintrin.h>  // AVX-512
#include "./vpx_config.h"
#include "./vpx_dsp_rtcd.h"

#include "vpx_dsp/txfm_common.h"

#define FDCT32x32_2D_AVX512 vpx_fdct32x32_rd_avx512
#define FDCT32x32_HIGH_PRECISION 0
#include "vpx_dsp/x86/fwd_dct32x32_impl_avx512.h"
#undef FDCT32x32_2D_AVX512
#undef FDCT32x32_HIGH_PRECISION

#define FDCT32x32_2D_AVX512 vpx_fdct32x32_avx512
#define FDCT32x32_HIGH_PRECISION 1
#include "vpx_dsp/x86/fwd_dct32x32_impl_avx512.h"  // NOLINT
#undef FDCT32x32_2D_AVX512
#undef FDCT32x32_HIGH_PRECISION
